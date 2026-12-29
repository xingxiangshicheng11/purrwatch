# PurrWatch P1.1 Windows PowerShell 公共函数（兼容 Windows PowerShell 5.1）
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
if (-not $env:PYTHONIOENCODING) { $env:PYTHONIOENCODING = 'utf-8' }
$ErrorActionPreference = 'Continue'

function Write-Ok([string]$Text) { Write-Host "  [通过] $Text" -ForegroundColor Green }
function Write-Warn2([string]$Text) { Write-Host "  [警告] $Text" -ForegroundColor Yellow }
function Write-Err([string]$Text) { Write-Host "  [失败] $Text" -ForegroundColor Red }

function Get-PurrWatchRoot {
    param([string]$StartDir = $PSScriptRoot)
    if ($env:PURRWATCH_ROOT) {
        return (Resolve-Path -LiteralPath $env:PURRWATCH_ROOT).Path
    }
    $dir = $StartDir
    if (-not $dir) { $dir = (Get-Location).Path }
    while ($dir) {
        $compose = Join-Path (Join-Path $dir 'deploy') 'docker-compose.yml'
        $backendReq = Join-Path (Join-Path $dir 'backend') 'requirements.txt'
        if ((Test-Path -LiteralPath $compose) -and (Test-Path -LiteralPath $backendReq)) {
            return (Resolve-Path -LiteralPath $dir).Path
        }
        $parent = Split-Path -Parent $dir
        if ($parent -eq $dir) { break }
        $dir = $parent
    }
    throw "无法自动定位 PurrWatch 根目录；可设置 PURRWATCH_ROOT 环境变量"
}

function Find-PurrWatchPython {
    param(
        [string]$Root,
        [string]$Preferred = ''
    )
    $candidates = @()
    if ($Preferred) { $candidates += $Preferred }
    if ($env:PURRWATCH_PYTHON) { $candidates += $env:PURRWATCH_PYTHON }
    $venvPy = Join-Path (Join-Path (Join-Path $Root '.venv') 'Scripts') 'python.exe'
    if (Test-Path -LiteralPath $venvPy) { $candidates += $venvPy }
    $cmd = Get-Command 'python.exe' -ErrorAction SilentlyContinue
    if ($cmd) { $candidates += $cmd.Source }
    $cmd = Get-Command 'python' -ErrorAction SilentlyContinue
    if ($cmd) { $candidates += $cmd.Source }
    foreach ($item in $candidates) {
        if ($item -and (Test-Path -LiteralPath $item)) { return (Resolve-Path -LiteralPath $item).Path }
    }
    return $null
}

function Resolve-PurrWatchRecordingPython {
    param(
        [string]$Root,
        [string]$Preferred = ''
    )
    # Keep installation, diagnostics and scripts\media_pipeline.py / deploy\demo.ps1 consistent:
    # explicit override > PURRWATCH_RECORDING_PYTHON > PATH python (what `python script.py` runs) >
    # PURRWATCH_PYTHON > repository Python resolver (.venv / PATH).
    $candidates = @()
    if ($Preferred) { $candidates += $Preferred }
    if ($env:PURRWATCH_RECORDING_PYTHON) { $candidates += $env:PURRWATCH_RECORDING_PYTHON }
    $cmd = Get-Command 'python.exe' -ErrorAction SilentlyContinue
    if (-not $cmd) { $cmd = Get-Command 'python' -ErrorAction SilentlyContinue }
    if ($cmd -and $cmd.Source) { $candidates += $cmd.Source }
    if ($env:PURRWATCH_PYTHON) { $candidates += $env:PURRWATCH_PYTHON }
    $fallback = Find-PurrWatchPython -Root $Root
    if ($fallback) { $candidates += $fallback }
    foreach ($cand in ($candidates | Where-Object { $_ } | Select-Object -Unique)) {
        if (Test-Path -LiteralPath $cand) {
            return (Resolve-Path -LiteralPath $cand).Path
        }
    }
    return $null
}

function Test-PythonImports {
    param([string]$Python, [string[]]$Modules)
    if (-not $Python -or $Modules.Count -eq 0) { return $true }
    $code = 'import importlib.util,sys;mods=sys.argv[1:];missing=[m for m in mods if importlib.util.find_spec(m) is None];sys.stdout.write(chr(44).join(missing));sys.exit(1 if missing else 0)'
    $output = & $Python -c $code @Modules 2>&1
    return ($LASTEXITCODE -eq 0)
}

function Invoke-PurrWatchCli {
    param([string]$Root, [string]$Python, [string[]]$CliArgs, [switch]$Quiet)
    if (-not $Python) { throw "找不到 Python，无法执行 portable_cli.py" }
    $cli = Join-Path (Join-Path $Root 'scripts') 'portable_cli.py'
    if ($Quiet) {
        & $Python $cli @CliArgs *> $null
    } else {
        & $Python $cli @CliArgs
    }
}

function Get-ComposeSettingsJson {
    param([string]$Root, [string]$Python)
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ("purrwatch_compose_" + [Guid]::NewGuid().ToString('N') + ".json")
    $cliArgs = @('compose', '--root', $Root, '--json', $tmp)
    Invoke-PurrWatchCli -Root $Root -Python $Python -CliArgs $cliArgs -Quiet
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $tmp)) {
        throw "无法解析 Docker Compose 便携配置 (exit $LASTEXITCODE)"
    }
    $data = Get-Content -LiteralPath $tmp -Raw -Encoding UTF8 | ConvertFrom-Json
    Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
    return $data
}

function Invoke-NativeQuiet {
    param([string]$Exe, [string[]]$Arguments)
    $oldPref = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $Exe @Arguments *> $null
        return $LASTEXITCODE
    } catch {
        return 1
    } finally {
        $ErrorActionPreference = $oldPref
    }
}

function Test-DockerReady {
    $docker = Get-Command 'docker' -ErrorAction SilentlyContinue
    if (-not $docker) {
        Write-Err "未找到 docker 命令；请安装 Docker Desktop 并重开终端"
        return $false
    }
    if ((Invoke-NativeQuiet -Exe 'docker' -Arguments @('compose', 'version')) -ne 0) {
        Write-Err "docker compose 不可用；请安装/启用 Docker Desktop 的 Compose 插件"
        return $false
    }
    if ((Invoke-NativeQuiet -Exe 'docker' -Arguments @('info')) -ne 0) {
        Write-Err "Docker daemon 未就绪；请启动 Docker Desktop 后重试（脚本不会强制结束其他进程）"
        return $false
    }
    return $true
}
