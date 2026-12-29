# PurrWatch P1.1 Windows 依赖检查与安装（优先复用已有环境，不重复安装）
# 用法：powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1
#       powershell -ExecutionPolicy Bypass -File deploy\portable\windows\install.ps1 -WithAI
param(
    [string]$PythonExe = '',
    [string]$AiPython = '',
    [switch]$WithAI,
    [switch]$SkipFrontend,
    [switch]$SkipModels
)
. (Join-Path $PSScriptRoot '_common.ps1')

$root = Get-PurrWatchRoot -StartDir $PSScriptRoot
Write-Host "PurrWatch 根目录: $root"
$failures = 0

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

if (-not $SkipModels) {
    Write-Host "`n=== 5. 模型清单与 SHA256 校验 ==="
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
