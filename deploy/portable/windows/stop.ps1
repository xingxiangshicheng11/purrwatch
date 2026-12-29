# PurrWatch P1.1 Windows 一键停止：只停止本项目 Compose 服务与本次启动的桌面 AI
# 不执行 down -v，不删除容器数据和本地 data/storage；不停止其他 Docker 项目或无关进程。
param(
    [string]$ProjectName = '',
    [switch]$StopAIOnly,
    [switch]$StopAI
)
. (Join-Path $PSScriptRoot '_common.ps1')

$root = Get-PurrWatchRoot -StartDir $PSScriptRoot
$stoppedAi = $false
$aiPidFile = Join-Path (Join-Path (Join-Path (Join-Path $root 'storage') 'portable') 'windows') 'ai.pid'
if (Test-Path -LiteralPath $aiPidFile) {
    $aiPid = 0
    [void][int]::TryParse((Get-Content -LiteralPath $aiPidFile -Raw).Trim(), [ref]$aiPid)
    if ($aiPid -gt 0) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$aiPid" -ErrorAction SilentlyContinue
        if ($proc -and ($proc.CommandLine -like '*app.main*') -and ($proc.CommandLine -like "*$root*")) {
            Stop-Process -Id $aiPid -ErrorAction SilentlyContinue
            $stoppedAi = $true
            Write-Ok "已停止便携启动的桌面 AI (PID $aiPid)"
        } elseif ($proc) {
            Write-Warn2 "PID $aiPid 命令行不匹配本便携 AI，拒绝停止以免误杀无关进程"
        }
    }
    Remove-Item -LiteralPath $aiPidFile -Force -ErrorAction SilentlyContinue
} elseif ($StopAI) {
    Write-Host "未找到便携桌面 AI pidfile，跳过 AI 停止"
}
if ($StopAIOnly) { exit 0 }

if (-not (Test-DockerReady)) { exit 1 }
$python = Find-PurrWatchPython -Root $root
if ($python) {
    $settings = Get-ComposeSettingsJson -Root $root -Python $python
    if ($ProjectName) { $settings.project_name = $ProjectName }
    $project = [string]$settings.project_name
} else {
    $project = if ($ProjectName) { $ProjectName } elseif ($env:PURRWATCH_COMPOSE_PROJECT) { $env:PURRWATCH_COMPOSE_PROJECT } else { 'purrwatch-portable' }
}
$composeFile = Join-Path (Join-Path $root 'deploy') 'docker-compose.yml'
& docker compose -p $project -f $composeFile stop
if ($LASTEXITCODE -ne 0) { Write-Err "docker compose stop 失败"; exit 2 }
Write-Ok "已停止项目 $project 的容器（未删除容器/数据卷/data/storage）"
Write-Host "  如需重新启动：deploy\portable\windows\start.ps1"
exit 0
