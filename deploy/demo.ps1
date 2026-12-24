# PurrWatch 演示脚本：一条命令拉起后台 + 三类模拟数据
# 用法：
#   powershell -ExecutionPolicy Bypass -File deploy\demo.ps1
#   powershell -ExecutionPolicy Bypass -File deploy\demo.ps1 -DemoSeconds 60 -KeepBackend
# 说明：只启动进程和灌演示数据，不改数据库、不删文件；结束时会停掉自己起的进程。

param(
    [int]$DemoSeconds = 30,
    [int]$BackendPort = 8000,
    [switch]$KeepBackend,
    [switch]$SkipChecks
)

$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Started = @()

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "=== $Text ===" -ForegroundColor Cyan
}

function Write-Ok([string]$Text) { Write-Host "  [OK] $Text" -ForegroundColor Green }
function Write-Warn2([string]$Text) { Write-Host "  [!!] $Text" -ForegroundColor Yellow }

function Test-Port([int]$Port) {
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $client.Connect('127.0.0.1', $Port)
        $client.Close()
        return $true
    } catch {
        return $false
    }
}

# ---------------------------------------------------------------- 预检
if (-not $SkipChecks) {
    Write-Step '预检'

    $service = Get-Service mosquitto -ErrorAction SilentlyContinue
    if ($null -eq $service) {
        Write-Warn2 '找不到 mosquitto 服务，请先安装 Mosquitto（见 deploy\README.md）'
        exit 1
    } elseif ($service.Status -ne 'Running') {
        Write-Warn2 "mosquitto 状态是 $($service.Status)，尝试启动…"
        net start mosquitto | Out-Null
    } else {
        Write-Ok 'mosquitto 服务 Running'
    }

    if (Test-Port 1883) { Write-Ok 'MQTT 1883 可连接' } else { Write-Warn2 '1883 连不上，模拟器会报错'; exit 1 }
    Write-Ok "Python $(python -V 2>&1)"
}

# ---------------------------------------------------------------- 后台
Write-Step "启动后台（端口 $BackendPort）"

$env:PURRWATCH_MQTT_ENABLED = 'true'
$BackendProcess = $null

if (Test-Port $BackendPort) {
    try {
        $health = Invoke-RestMethod "http://127.0.0.1:$BackendPort/health" -TimeoutSec 2
        if ($health.status -eq 'ok') {
            Write-Ok "端口已有一个健康的后台，直接复用：http://127.0.0.1:$BackendPort"
        }
    } catch {
        Write-Warn2 "端口 $BackendPort 被占用且不是本项目后台，请先关掉占用进程"; exit 1
    }
} else {
    $BackendProcess = Start-Process -FilePath 'python' `
        -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', $BackendPort `
        -WorkingDirectory (Join-Path $RepoRoot 'backend') `
        -PassThru -WindowStyle Hidden
    $Started += $BackendProcess

    $deadline = (Get-Date).AddSeconds(25)
    $ready = $false
    while ((Get-Date) -lt $deadline) {
        try {
            $health = Invoke-RestMethod "http://127.0.0.1:$BackendPort/health" -TimeoutSec 2
            if ($health.status -eq 'ok') { $ready = $true; break }
        } catch { Start-Sleep -Milliseconds 500 }
    }
    if (-not $ready) { Write-Warn2 '后台 25 秒内没起来，检查 backend 依赖是否装好'; exit 1 }
    Write-Ok "后台就绪：http://127.0.0.1:$BackendPort  （文档 /docs）"
}

# ---------------------------------------------------------------- 模拟数据源
Write-Step "启动模拟数据源（运行 $DemoSeconds 秒）"

$SensorProcess = Start-Process -FilePath 'python' `
    -ArgumentList 'simulator\sensor_sim.py', '--node-id', 'bowls-01', '--count', '0', '--run-seconds', $DemoSeconds `
    -WorkingDirectory $RepoRoot -PassThru -WindowStyle Hidden
$Started += $SensorProcess
Write-Ok "传感器节点 bowls-01 已启动（1Hz 遥测）"

$DeviceProcess = Start-Process -FilePath 'python' `
    -ArgumentList 'simulator\virtual_devices.py', '--run-seconds', $DemoSeconds, '--state-interval', '10' `
    -WorkingDirectory $RepoRoot -PassThru -WindowStyle Hidden
$Started += $DeviceProcess
Write-Ok '虚拟设备已启动（空调/风扇/加湿器/出粮器）'

# ---------------------------------------------------------------- AI 场景
Write-Step '灌 AI 场景事件'
$scenarios = @(
    @{ name = 'feed'; desc = '进食（重量 -18g，融合出疑似进食）' },
    @{ name = 'forbidden'; desc = '进入禁区（出告警）' },
    @{ name = 'multi-cat'; desc = '多猫同框（身份不确定）' },
    @{ name = 'anomaly'; desc = '异常事件（疑似猫冲突）' }
)

foreach ($item in $scenarios) {
    & python 'simulator\ai_event_sim.py' --scenario $item.name --step-delay 0.4 | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Ok "$($item.name)：$($item.desc)"
    } else {
        Write-Warn2 "$($item.name) 发布失败"
    }
    Start-Sleep -Seconds 1
}

# ---------------------------------------------------------------- 演示入口
Write-Step '演示入口'
Write-Host "  页面：http://127.0.0.1:5173        （先在 frontend 目录 npm run dev）" -ForegroundColor White
Write-Host "  接口：http://127.0.0.1:$BackendPort/docs" -ForegroundColor White
Write-Host "  遥测：http://127.0.0.1:$BackendPort/api/telemetry/latest?node_id=bowls-01" -ForegroundColor White
Write-Host "  事件：http://127.0.0.1:$BackendPort/api/events?limit=10" -ForegroundColor White
Write-Host "  告警：http://127.0.0.1:$BackendPort/api/alerts" -ForegroundColor White
Write-Host ""
Write-Host "  建议演示顺序：环境页实时数据 → 事件页疑似进食 → 设备页下发指令 → 告警列表" -ForegroundColor DarkGray

# ---------------------------------------------------------------- 收尾
Write-Step '收尾'
if ($KeepBackend) {
    Write-Host "  -KeepBackend 已开启，后台保留。数据源到期自动退出。" -ForegroundColor Yellow
    Write-Host "  停止后台：Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { \$_.CommandLine -like '*uvicorn*' } | ForEach-Object { Stop-Process -Id \$_.ProcessId -Force }" -ForegroundColor DarkGray
} else {
    Write-Host "  等待数据源跑完（约 $DemoSeconds 秒）…" -ForegroundColor DarkGray
    $deadline = (Get-Date).AddSeconds($DemoSeconds + 10)
    while ((Get-Date) -lt $deadline) {
        $alive = @($Started | Where-Object { $_.HasExited -eq $false -and $_.Id -ne $BackendProcess.Id })
        if ($alive.Count -eq 0) { break }
        Start-Sleep -Seconds 1
    }
}

foreach ($process in $Started) {
    if ($null -eq $process) { continue }
    if ($KeepBackend -and $process.Id -eq $BackendProcess.Id) { continue }
    if ($process.HasExited -eq $false) {
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
    }
}
Write-Ok '脚本启动的进程已全部停止'
