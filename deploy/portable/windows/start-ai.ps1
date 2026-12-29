# PurrWatch P1.1 桌面 PyTorch AI 启动（默认行为 A / 身份关闭，配置来自现有模板或本地配置）
param(
    [string]$AiPython = '',
    [string]$BaseConfig = '',
    [string]$Source = '',
    [string]$Device = '',
    [string]$Weights = '',
    [switch]$DryRun,
    [string]$Jsonl = '',
    [int]$MaxFrames = 0,
    [switch]$Foreground
)
. (Join-Path $PSScriptRoot '_common.ps1')

$root = Get-PurrWatchRoot -StartDir $PSScriptRoot
$python = Find-PurrWatchPython -Root $root
if (-not $python) { Write-Err "未找到 Python；请先运行 install.ps1"; exit 1 }

$aiMods = @('torch', 'ultralytics', 'cv2', 'numpy', 'yaml', 'paho.mqtt.client')
$aiCandidates = @()
if ($AiPython) { $aiCandidates += $AiPython }
if ($env:PURRWATCH_AI_PYTHON) { $aiCandidates += $env:PURRWATCH_AI_PYTHON }
$aiCandidates += $python
$chosenAi = ''
foreach ($cand in ($aiCandidates | Select-Object -Unique)) {
    if ($cand -and (Test-Path -LiteralPath $cand) -and (Test-PythonImports -Python $cand -Modules $aiMods)) {
        $chosenAi = $cand; break
    }
}
if (-not $chosenAi) {
    Write-Err "未找到具备 torch/ultralytics/cv2 的 Python；复用已有环境并设置 PURRWATCH_AI_PYTHON，或运行 install.ps1 -WithAI"
    exit 2
}

$outConfig = Join-Path (Join-Path (Join-Path (Join-Path $root 'storage') 'portable') 'windows') 'ai_config.yaml'
$cliArgs = @('ai-config', '--root', $root, '--out', $outConfig)
if ($BaseConfig) { $cliArgs += @('--base-config', $BaseConfig) }
if ($Source) { $cliArgs += @('--source', $Source) }
if ($Device) { $cliArgs += @('--device', $Device) }
if ($Weights) { $cliArgs += @('--weights', $Weights) }
# 使用所选 AI Python 解析/校验模型（校验逻辑仅标准库）
$cli = Join-Path (Join-Path $root 'scripts') 'portable_cli.py'
$outText = & $chosenAi $cli @cliArgs 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Err "生成桌面 AI 运行时配置失败：$($outText -join "`n")"
    exit 2
}
Write-Ok "已生成运行时配置（不改模板，本地文件不入库）：$outConfig"

$aiArgs = @('-m', 'app.main', '--config', "`"$outConfig`"")
if ($DryRun) { $aiArgs += '--dry-run' }
if ($Jsonl) { $aiArgs += @('--jsonl', "`"$Jsonl`"") }
if ($MaxFrames -gt 0) { $aiArgs += @('--max-frames', "$MaxFrames") }
$aiDir = Join-Path $root 'ai-service'
$logDir = Join-Path (Join-Path (Join-Path $root 'storage') 'portable') 'windows'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

if ($Foreground) {
    Push-Location $aiDir
    try {
        & $chosenAi @aiArgs
        $code = $LASTEXITCODE
    } finally { Pop-Location }
    exit $code
}

$pidFile = Join-Path $logDir 'ai.pid'
if (Test-Path -LiteralPath $pidFile) {
    $oldPid = 0
    [void][int]::TryParse((Get-Content -LiteralPath $pidFile -Raw).Trim(), [ref]$oldPid)
    if ($oldPid -gt 0) {
        $oldProc = Get-CimInstance Win32_Process -Filter "ProcessId=$oldPid" -ErrorAction SilentlyContinue
        if ($oldProc -and ($oldProc.CommandLine -like '*app.main*') -and ($oldProc.CommandLine -like "*$root*")) {
            Write-Warn2 "桌面 AI 已在运行 (PID $oldPid)；如需重启先运行 stop.ps1 -StopAIOnly"
            exit 1
        }
    }
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
}

$stdout = Join-Path $logDir 'ai.out.log'
$stderr = Join-Path $logDir 'ai.err.log'
$proc = Start-Process -FilePath $chosenAi -ArgumentList $aiArgs -WorkingDirectory $aiDir -PassThru -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr
Start-Sleep -Seconds 2
if ($proc.HasExited) {
    Write-Err "桌面 AI 启动后立即退出（code=$($proc.ExitCode)）；查看 $stderr"
    exit 3
}
Set-Content -LiteralPath $pidFile -Value $proc.Id -Encoding ASCII
Write-Ok "桌面 AI 已后台启动 (PID $($proc.Id))"
Write-Host "  配置: $outConfig"
Write-Host "  日志: $stdout / $stderr"
Write-Host "  停止: powershell -ExecutionPolicy Bypass -File deploy\portable\windows\stop.ps1 -StopAIOnly"
exit 0
