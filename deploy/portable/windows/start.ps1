# PurrWatch P1.1 Windows 一键启动（复用团队 deploy/docker-compose.yml）
# 不强制结束其他程序，不删除容器/数据卷；使用独立项目名与容器前缀避免影响其他 Docker 项目。
param(
    [string]$HostAddress = '',
    [string]$PublicHost = '',
    [string]$ProjectName = '',
    [string]$ContainerPrefix = '',
    [int]$MqttPort = 0,
    [int]$BackendPort = 0,
    [int]$FrontendPort = 0,
    [int]$RtspPort = 0,
    [int]$HlsPort = 0,
    [switch]$NoBuild,
    [int]$WaitSeconds = 90,
    [switch]$WithAI
)
. (Join-Path $PSScriptRoot '_common.ps1')

$root = Get-PurrWatchRoot -StartDir $PSScriptRoot
$python = Find-PurrWatchPython -Root $root
if (-not $python) { Write-Err "未找到 Python；请先运行 install.ps1"; exit 1 }
if (-not (Test-DockerReady)) { exit 2 }

$cliArgs = @('compose', '--root', $root)
if ($HostAddress) { $cliArgs += @('--host', $HostAddress) }
if ($ProjectName) { $cliArgs += @('--project-name', $ProjectName) }
if ($ContainerPrefix) { $cliArgs += @('--container-prefix', $ContainerPrefix) }
if ($MqttPort -gt 0) { $cliArgs += @('--mqtt-port', "$MqttPort") }
if ($BackendPort -gt 0) { $cliArgs += @('--backend-port', "$BackendPort") }
if ($FrontendPort -gt 0) { $cliArgs += @('--frontend-port', "$FrontendPort") }
if ($RtspPort -gt 0) { $cliArgs += @('--rtsp-port', "$RtspPort") }
if ($HlsPort -gt 0) { $cliArgs += @('--hls-port', "$HlsPort") }

$tmp = Join-Path ([IO.Path]::GetTempPath()) ("purrwatch_compose_" + [Guid]::NewGuid().ToString('N') + ".json")
$checkArgs = $cliArgs + @('--check-ports', '--json', $tmp)
Invoke-PurrWatchCli -Root $root -Python $python -CliArgs $checkArgs -Quiet
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $tmp)) { Write-Err "解析 Compose 配置失败"; exit 1 }
$settings = Get-Content -LiteralPath $tmp -Raw -Encoding UTF8 | ConvertFrom-Json
Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue

$env:PURRWATCH_COMPOSE_PROJECT = [string]$settings.project_name
$env:PURRWATCH_CONTAINER_PREFIX = [string]$settings.container_prefix
$env:PURRWATCH_MQTT_PORT = [string]$settings.mqtt_port
$env:PURRWATCH_BACKEND_PORT = [string]$settings.backend_port
$env:PURRWATCH_FRONTEND_PORT = [string]$settings.frontend_port
$env:PURRWATCH_RTSP_PORT = [string]$settings.rtsp_port
$env:PURRWATCH_HLS_PORT = [string]$settings.hls_port
$env:PURRWATCH_MEDIA_HLS_BASE = [string]$settings.media_hls_base
$env:PURRWATCH_HOST = [string]$settings.host
$env:PURRWATCH_API_BASE = "http://$($settings.host):$($settings.backend_port)"

$composeFile = Join-Path (Join-Path $root 'deploy') 'docker-compose.yml'
$composeBase = @('compose', '-p', [string]$settings.project_name, '-f', $composeFile)
$running = @(& docker @composeBase ps --status running --services 2>$null | Where-Object { $_ })
if ($running.Count -eq 0) {
    $conflicts = @($settings.port_conflicts)
    if ($conflicts.Count -gt 0) {
        Write-Err "端口占用冲突（脚本不会强制结束其他程序）："
        foreach ($item in $conflicts) {
            Write-Host "  - $($item.service) 端口 $($item.port): $($item.detail)（可修改 -MqttPort/-BackendPort/-FrontendPort/-RtspPort/-HlsPort 或 .env）"
        }
        exit 4
    }
} else {
    Write-Ok "检测到本项目已有运行中的服务（$($running -join ', ')），将复用/更新而不删除数据"
}

Write-Host "启动 Docker Compose 服务（Mosquitto / Backend / Frontend / MediaMTX）..."
$upArgs = $composeBase + @('up', '-d')
if (-not $NoBuild) { $upArgs += '--build' }
& docker @upArgs
if ($LASTEXITCODE -ne 0) { Write-Err "docker compose up 失败"; exit 5 }

$deadline = (Get-Date).AddSeconds($WaitSeconds)
$ready = $false
while ((Get-Date) -lt $deadline) {
    $jsonPath = Join-Path ([IO.Path]::GetTempPath()) ("purrwatch_diag_" + [Guid]::NewGuid().ToString('N') + ".json")
    $diagArgs = @(
        'diagnose', '--platform', 'windows', '--root', $root,
        '--host', [string]$settings.host,
        '--mqtt-port', [string]$settings.mqtt_port,
        '--backend-port', [string]$settings.backend_port,
        '--frontend-port', [string]$settings.frontend_port,
        '--rtsp-port', [string]$settings.rtsp_port,
        '--hls-port', [string]$settings.hls_port,
        '--json', $jsonPath
    )
    Invoke-PurrWatchCli -Root $root -Python $python -CliArgs $diagArgs -Quiet
    if (Test-Path -LiteralPath $jsonPath) {
        $summary = Get-Content -LiteralPath $jsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
        Remove-Item -LiteralPath $jsonPath -Force -ErrorAction SilentlyContinue
        $coreFailures = @($summary.results | Where-Object {
            $_.status -eq 'fail' -and $_.category -eq 'service' -and $_.name -in @('MQTT Broker', 'Backend Health API', 'Frontend 服务', 'RTSP 服务')
        })
        if ($coreFailures.Count -eq 0) { $ready = $true; break }
    }
    Start-Sleep -Seconds 3
}
if (-not $ready) {
    Write-Err "服务在 $WaitSeconds 秒内未全部就绪；运行 diagnose.ps1 查看详细诊断（容器保留，不会自动删除数据）"
    exit 6
}
Write-Ok "Docker 服务已就绪"
Write-Host "  Backend : http://$($settings.host):$($settings.backend_port)/health  (文档 /docs)"
Write-Host "  Frontend: http://$($settings.host):$($settings.frontend_port)/"
Write-Host "  MQTT    : $($settings.host):$($settings.mqtt_port)"
Write-Host "  RTSP    : rtsp://$($settings.host):$($settings.rtsp_port)/cam_bowls"
Write-Host "  HLS     : http://$($settings.host):$($settings.hls_port)/cam_bowls/index.m3u8"
if ($WithAI) {
    & (Join-Path $PSScriptRoot 'start-ai.ps1')
    if ($LASTEXITCODE -ne 0) { Write-Warn2 "桌面 AI 启动未成功；可单独运行 start-ai.ps1 排查" }
} else {
    Write-Host "  桌面 PyTorch AI 未随本次启动；如需启动运行 start-ai.ps1"
}
exit 0
