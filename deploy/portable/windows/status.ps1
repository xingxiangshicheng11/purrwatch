# PurrWatch P1.1 Windows 状态查询
param(
    [string]$ProjectName = ''
)
. (Join-Path $PSScriptRoot '_common.ps1')

$root = Get-PurrWatchRoot -StartDir $PSScriptRoot
$python = Find-PurrWatchPython -Root $root
if ($python) {
    $cliArgs = @('compose', '--root', $root)
    if ($ProjectName) { $cliArgs += @('--project-name', $ProjectName) }
    try {
        $settings = Get-ComposeSettingsJson -Root $root -Python $python
        if ($ProjectName) { $settings.project_name = $ProjectName }
        $composeFile = Join-Path (Join-Path $root 'deploy') 'docker-compose.yml'
        Write-Host "=== Docker Compose 状态（项目 $($settings.project_name)） ==="
        if (Get-Command docker -ErrorAction SilentlyContinue) {
            & docker compose -p ([string]$settings.project_name) -f $composeFile ps
            if ($LASTEXITCODE -ne 0) { Write-Warn2 "docker compose ps 失败（Docker Desktop 可能未启动）" }
        }
    } catch {
        Write-Warn2 $_.Exception.Message
    }
    Write-Host "`n=== 运行诊断 ==="
    $diagArgs = @('diagnose', '--platform', 'windows', '--root', $root)
    Invoke-PurrWatchCli -Root $root -Python $python -CliArgs $diagArgs
    exit 0
}
Write-Err "未找到 Python，无法执行完整状态检查；请运行 install.ps1 或设置 PURRWATCH_PYTHON"
exit 1
