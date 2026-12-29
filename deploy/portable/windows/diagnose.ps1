# PurrWatch P1.1 Windows 一键诊断（通过/警告/失败/不适用；不泄漏密码或 Token）
param(
    [string]$HostAddress = '127.0.0.1',
    [string]$MqttHost = '',
    [int]$MqttPort = 1883,
    [string]$BackendUrl = '',
    [string]$FrontendUrl = '',
    [string]$RtspHost = '',
    [int]$RtspPort = 8554,
    [string]$HlsUrl = '',
    [string]$ApiBase = '',
    [string]$CameraId = 'cam_bowls',
    [int]$BackendPort = 8001,
    [int]$FrontendPort = 8080,
    [int]$HlsPort = 8888,
    [string]$Config = '',
    [string]$LocalJson = '',
    [switch]$RequireAI,
    [switch]$WithRecording,
    [string]$JsonPath = ''
)
. (Join-Path $PSScriptRoot '_common.ps1')

$root = Get-PurrWatchRoot -StartDir $PSScriptRoot
$python = Find-PurrWatchPython -Root $root
if (-not $python) { Write-Err "未找到 Python；请先运行 install.ps1"; exit 1 }
$recordingPython = Resolve-PurrWatchRecordingPython -Root $root
$diagArgs = @(
    'diagnose', '--platform', 'windows', '--root', $root,
    '--host', $HostAddress, '--mqtt-port', "$MqttPort",
    '--backend-port', "$BackendPort", '--frontend-port', "$FrontendPort",
    '--rtsp-port', "$RtspPort", '--hls-port', "$HlsPort",
    '--camera-id', $CameraId
)
if ($MqttHost) { $diagArgs += @('--mqtt-host', $MqttHost) }
if ($BackendUrl) { $diagArgs += @('--backend-url', $BackendUrl) }
if ($FrontendUrl) { $diagArgs += @('--frontend-url', $FrontendUrl) }
if ($RtspHost) { $diagArgs += @('--rtsp-host', $RtspHost) }
if ($HlsUrl) { $diagArgs += @('--hls-url', $HlsUrl) }
if ($ApiBase) { $diagArgs += @('--api-base', $ApiBase) }
if ($Config) { $diagArgs += @('--config', $Config) }
if ($LocalJson) { $diagArgs += @('--local-json', $LocalJson) }
if ($RequireAI) { $diagArgs += '--require-ai' }
if ($WithRecording) { $diagArgs += '--require-recording' }
if ($recordingPython) { $diagArgs += @('--recording-python', $recordingPython) }
if ($JsonPath) { $diagArgs += @('--json', $JsonPath) }
Invoke-PurrWatchCli -Root $root -Python $python -CliArgs $diagArgs
exit $LASTEXITCODE
