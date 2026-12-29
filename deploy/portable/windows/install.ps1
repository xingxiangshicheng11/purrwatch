# PurrWatch P1.1 Windows 依赖检查与安装（优先复用已有环境，不重复安装）
# 用法：powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1
#       powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1 -WithAI
#       powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1 -WithRecording
# 说明：-WithRecording 仅检查/安装可选录像依赖（FFmpeg/ffprobe/httpx），不会启动录像；
#       FFmpeg 用户范围安装请在普通（非管理员）PowerShell 中运行，避免管理员上下文冲突。
param(
    [string]$PythonExe = '',
    [string]$AiPython = '',
    [string]$RecordingPython = '',
    [switch]$WithAI,
    [switch]$WithRecording,
    [switch]$SkipFrontend,
    [switch]$SkipModels
)
. (Join-Path $PSScriptRoot '_common.ps1')

$root = Get-PurrWatchRoot -StartDir $PSScriptRoot
Write-Host "PurrWatch 根目录: $root"
$failures = 0

function Test-IsAdministratorContext {
    try {
        $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
        $principal = New-Object Security.Principal.WindowsPrincipal($identity)
        return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    } catch {
        return $false
    }
}

function Find-WinGetToolPath {
    param([string]$Name)
    if (-not $env:LOCALAPPDATA) { return '' }
    $links = Join-Path (Join-Path (Join-Path $env:LOCALAPPDATA 'Microsoft') 'WinGet') 'Links'
    $linkExe = Join-Path $links ($Name + '.exe')
    if (Test-Path -LiteralPath $linkExe) { return $linkExe }
    $packages = Join-Path (Join-Path (Join-Path $env:LOCALAPPDATA 'Microsoft') 'WinGet') 'Packages'
    if (Test-Path -LiteralPath $packages) {
        $candidates = Get-ChildItem -LiteralPath $packages -Directory -Filter 'Gyan.FFmpeg*' -ErrorAction SilentlyContinue |
            ForEach-Object { Get-ChildItem -LiteralPath $_.FullName -Directory -Filter 'ffmpeg-*' -ErrorAction SilentlyContinue } |
            ForEach-Object { Join-Path (Join-Path $_.FullName 'bin') ($Name + '.exe') } |
            Where-Object { Test-Path -LiteralPath $_ }
        if ($candidates) { return @($candidates | Sort-Object)[-1] }
    }
    return ''
}

function Get-RecordingToolInfo {
    param([string]$Name)
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source) {
        return [pscustomobject]@{ Path = $cmd.Source; OnPath = $true }
    }
    $fallback = Find-WinGetToolPath -Name $Name
    if ($fallback) {
        return [pscustomobject]@{ Path = $fallback; OnPath = $false }
    }
    return $null
}

Write-Host "`n=== 1. Python 与后端依赖 ==="
$basePython = Find-PurrWatchPython -Root $root -Preferred $PythonExe
if (-not $basePython) {
    Write-Err "未找到 Python；请安装 Python 3.11+（推荐 3.13）并加入 PATH"
    exit 1
}
$pyVersion = & $basePython --version 2>&1
Write-Ok "检测到 Python: $basePython ($pyVersion)"
$backendMods = @('fastapi', 'uvicorn', 'sqlalchemy', 'pydantic', 'httpx', 'paho.mqtt.client', 'pytest')
$backendPython = $basePython
if (Test-PythonImports -Python $basePython -Modules $backendMods) {
    Write-Ok "复用已有 Python 环境（后端依赖已安装）：$basePython"
} else {
    $venvPython = Join-Path (Join-Path (Join-Path $root '.venv') 'Scripts') 'python.exe'
    if ((Test-Path -LiteralPath $venvPython) -and (Test-PythonImports -Python $venvPython -Modules $backendMods)) {
        Write-Ok "复用已有 .venv（后端依赖已安装）：$venvPython"
        $backendPython = $venvPython
    } else {
        if (-not (Test-Path -LiteralPath $venvPython)) {
            Write-Host "  创建 .venv ..."
            & $basePython -m venv (Join-Path $root '.venv')
            if ($LASTEXITCODE -ne 0) { Write-Err "创建 .venv 失败"; exit 1 }
        }
        $backendPython = $venvPython
        Write-Host "  安装 backend/requirements.txt 到 .venv ..."
        & $backendPython -m pip install --upgrade pip | Out-Null
        & $backendPython -m pip install -r (Join-Path (Join-Path $root 'backend') 'requirements.txt')
        if ($LASTEXITCODE -ne 0) { Write-Err "后端依赖安装失败"; $failures += 1 } else { Write-Ok "后端依赖安装完成" }
    }
}

Write-Host "`n=== 2. Node.js 与前端依赖 ==="
$node = Get-Command 'node' -ErrorAction SilentlyContinue
$npm = Get-Command 'npm' -ErrorAction SilentlyContinue
if (-not $node -or -not $npm) {
    Write-Warn2 "未找到 Node.js/npm；Docker 前端构建与 npm dev 需要 Node.js 20+"
} else {
    Write-Ok "复用已有 Node: $(& node --version) / npm $(& npm --version)"
    if (-not $SkipFrontend) {
        $nodeModules = Join-Path (Join-Path $root 'frontend') 'node_modules'
        if (Test-Path -LiteralPath $nodeModules) {
            Write-Ok "复用已有 frontend/node_modules（跳过 npm install）"
        } else {
            Write-Host "  安装 frontend 依赖 ..."
            $lock = Join-Path (Join-Path $root 'frontend') 'package-lock.json'
            Push-Location (Join-Path $root 'frontend')
            if (Test-Path -LiteralPath $lock) { & npm ci } else { & npm install }
            $npmCode = $LASTEXITCODE
            Pop-Location
            if ($npmCode -ne 0) { Write-Err "前端依赖安装失败"; $failures += 1 } else { Write-Ok "前端依赖安装完成" }
        }
    }
}

Write-Host "`n=== 3. Docker Desktop / Docker Compose ==="
if (Test-DockerReady) {
    Write-Ok "Docker daemon 与 Docker Compose 已就绪"
}

Write-Host "`n=== 4. 桌面 AI 依赖 ==="
$aiCandidates = @()
if ($AiPython) { $aiCandidates += $AiPython }
if ($env:PURRWATCH_AI_PYTHON) { $aiCandidates += $env:PURRWATCH_AI_PYTHON }
$aiCandidates += $basePython
$aiCandidates += $backendPython
$aiMods = @('torch', 'ultralytics', 'cv2', 'numpy', 'yaml', 'paho.mqtt.client')
$foundAi = ''
foreach ($cand in ($aiCandidates | Select-Object -Unique)) {
    if ($cand -and (Test-Path -LiteralPath $cand) -and (Test-PythonImports -Python $cand -Modules $aiMods)) {
        $foundAi = $cand
        break
    }
}
if ($foundAi) {
    Write-Ok "复用已有桌面 AI Python 环境：$foundAi"
    Write-Host "  启动桌面 AI: powershell -ExecutionPolicy Bypass -File deploy\portable\windows\start-ai.ps1 -AiPython `"$foundAi`""
} elseif ($WithAI) {
    $targetAiPy = if ($AiPython) { $AiPython } else { $backendPython }
    Write-Host "  未找到完整 AI 依赖，将安装 ai-service/requirements-heavy.txt 到 $targetAiPy（PyTorch 较大，请耐心等待）"
    & $targetAiPy -m pip install -r (Join-Path (Join-Path $root 'ai-service') 'requirements-heavy.txt')
    if ($LASTEXITCODE -ne 0) { Write-Err "AI 依赖安装失败"; $failures += 1 } else { Write-Ok "AI 依赖安装完成" }
} else {
    Write-Warn2 "未找到已安装的桌面 AI 依赖（torch/ultralytics/cv2）；如需桌面推理可复用已有环境并设置 PURRWATCH_AI_PYTHON，或加 -WithAI 安装"
}

Write-Host "`n=== 5. 可选录像依赖（FFmpeg/ffprobe/httpx；不启动录像） ==="
$ffmpegInfo = Get-RecordingToolInfo -Name 'ffmpeg'
$ffprobeInfo = Get-RecordingToolInfo -Name 'ffprobe'
$missingTools = @()
if (-not $ffmpegInfo) { $missingTools += 'ffmpeg' }
if (-not $ffprobeInfo) { $missingTools += 'ffprobe' }
if ($missingTools.Count -eq 0) {
    Write-Ok "复用已有 FFmpeg: $($ffmpegInfo.Path)；ffprobe: $($ffprobeInfo.Path)"
    if (-not ($ffmpegInfo.OnPath -and $ffprobeInfo.OnPath)) {
        Write-Warn2 "FFmpeg/ffprobe 已安装但不在当前会话 PATH（通过 WinGet 用户目录找到）；请关闭并重新打开 PowerShell 刷新 PATH"
    }
} elseif (-not $WithRecording) {
    Write-Warn2 "缺少录像依赖: $($missingTools -join ', ')；基础部署不需要录像可忽略；如需手动录像测试请运行 install.ps1 -WithRecording"
} else {
    Write-Host "  缺少录像依赖: $($missingTools -join ', ')；尝试用户范围安装 FFmpeg（不重复安装已有包）..."
    $winget = Get-Command 'winget' -ErrorAction SilentlyContinue
    if (-not $winget) {
        Write-Err "未找到 winget，无法自动安装 FFmpeg；请手动安装 FFmpeg/ffprobe 并加入 PATH（或安装 App Installer 后在普通 PowerShell 重试 -WithRecording）"
        $failures += 1
    } elseif (Test-IsAdministratorContext) {
        Write-Err "当前 PowerShell 是管理员上下文；winget --scope user 用户范围安装会与管理员上下文冲突。请在普通（非管理员）PowerShell 中重新运行 install.ps1 -WithRecording，或手动安装 FFmpeg/ffprobe 并加入 PATH"
        $failures += 1
    } else {
        & winget install --id Gyan.FFmpeg -e --scope user --accept-source-agreements --accept-package-agreements --disable-interactivity
        if ($LASTEXITCODE -ne 0) {
            Write-Err "winget 用户范围安装 FFmpeg 失败（退出码 $LASTEXITCODE）；请检查网络或手动安装 FFmpeg/ffprobe 并加入 PATH"
            $failures += 1
        } else {
            $ffmpegInfo = Get-RecordingToolInfo -Name 'ffmpeg'
            $ffprobeInfo = Get-RecordingToolInfo -Name 'ffprobe'
            if ($ffmpegInfo -and $ffprobeInfo) {
                Write-Ok "FFmpeg 用户范围安装完成：$($ffmpegInfo.Path)"
                Write-Warn2 "PATH 刷新要求：请关闭并重新打开 PowerShell（或注销/重新登录）后，再运行 install.ps1 / diagnose.ps1 / scripts\media_pipeline.py；不要在管理员上下文重复安装"
                if (-not ($ffmpegInfo.OnPath -and $ffprobeInfo.OnPath)) {
                    Write-Warn2 "当前会话 PATH 尚未刷新；重新打开终端后 ffmpeg/ffprobe 才会直接出现在 PATH（media_pipeline.py 会兜底查找 WinGet 包目录）"
                }
            } else {
                Write-Err "winget 返回成功但未找到 ffmpeg/ffprobe；请关闭并重新打开 PowerShell 刷新 PATH 后重新运行 install.ps1 -WithRecording"
                $failures += 1
            }
        }
    }
}

# 实际执行 scripts\media_pipeline.py 的 Python：显式参数/环境变量 > 普通终端 python（PATH）> backendPython
$recordingPythonCandidates = @()
if ($RecordingPython) { $recordingPythonCandidates += $RecordingPython }
if ($env:PURRWATCH_RECORDING_PYTHON) { $recordingPythonCandidates += $env:PURRWATCH_RECORDING_PYTHON }
$pathPy = Get-Command 'python.exe' -ErrorAction SilentlyContinue
if (-not $pathPy) { $pathPy = Get-Command 'python' -ErrorAction SilentlyContinue }
if ($pathPy -and $pathPy.Source) { $recordingPythonCandidates += $pathPy.Source }
if ($env:PURRWATCH_PYTHON) { $recordingPythonCandidates += $env:PURRWATCH_PYTHON }
$recordingPythonCandidates += $backendPython
$recordingPython = ''
foreach ($cand in ($recordingPythonCandidates | Where-Object { $_ } | Select-Object -Unique)) {
    if (Test-Path -LiteralPath $cand) {
        $recordingPython = (Resolve-Path -LiteralPath $cand).Path
        break
    }
}
if ($recordingPython) {
    Write-Host "  实际执行录像脚本的 Python: $recordingPython"
    if (Test-PythonImports -Python $recordingPython -Modules @('httpx')) {
        Write-Ok "复用已有 httpx（录像登记依赖）：$recordingPython"
    } elseif ($WithRecording) {
        Write-Host "  缺少 httpx，安装到实际执行录像脚本的 Python 环境：$recordingPython ..."
        & $recordingPython -m pip install httpx
        if ($LASTEXITCODE -ne 0 -or -not (Test-PythonImports -Python $recordingPython -Modules @('httpx'))) {
            Write-Err "httpx 安装失败（Python: $recordingPython）；请检查 pip/网络或手动执行 `"$recordingPython`" -m pip install httpx"
            $failures += 1
        } else {
            Write-Ok "httpx 安装完成（$recordingPython）"
        }
    } else {
        Write-Warn2 "录像脚本 Python 缺少 httpx（数据库 POST /api/recordings 登记需要）：$recordingPython；基础部署不需要录像可忽略；如需录像请运行 install.ps1 -WithRecording 或执行 `"$recordingPython`" -m pip install httpx"
    }
    Write-Host "  后续手动录像请使用该解释器（脚本不会自动启动录像）：`"$recordingPython`" scripts\media_pipeline.py record ... --api-base http://127.0.0.1:8001"
} else {
    Write-Warn2 "未找到可用的录像脚本 Python；无法检查/安装 httpx"
    if ($WithRecording) { $failures += 1 }
}

if (-not $SkipModels) {
    Write-Host "`n=== 6. 模型清单与 SHA256 校验 ==="
    Invoke-PurrWatchCli -Root $root -Python $backendPython -CliArgs @('models', 'verify', '--root', $root)
    if ($LASTEXITCODE -ne 0) {
        Write-Warn2 "部分模型缺失或 SHA256 不一致；请按 docs/P1_1_PORTABLE_DEPLOYMENT.md 放置模型或设置环境变量"
    }
}

if ($failures -gt 0) {
    Write-Err "安装检查存在 $failures 项失败"
    exit 1
}
Write-Ok "Windows 依赖检查/安装完成（未安装任何模型/视频/本地配置到 Git）"
exit 0
