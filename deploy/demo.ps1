# PurrWatch 演示脚本：一条命令拉起后台 + 三类模拟数据 + 摄像头 HLS 画面
# 用法：
#   pwsh -ExecutionPolicy Bypass -File deploy\demo.ps1
#   pwsh -ExecutionPolicy Bypass -File deploy\demo.ps1 -DemoSeconds 60 -KeepBackend
#   pwsh -ExecutionPolicy Bypass -File deploy\demo.ps1 -SkipMedia        # 不启 MediaMTX
# 说明：只启动进程和灌演示数据，不改数据库、不删文件；结束时会停掉自己起的进程。

param(
    [int]$DemoSeconds = 30,
    [int]$BackendPort = 8000,
    [switch]$KeepBackend,
    [switch]$SkipChecks,
    [switch]$SkipLogin,
    [switch]$SkipMedia,
    [string]$Username = 'demo',
    [string]$Password = 'demo123456',
    [int]$RecordSegment = 20,
    [switch]$SkipRecord,
    [string]$MediaSource = '',
    [string]$MediaMtxExe = '',
    [string]$FfmpegExe = '',
    [string]$FfprobeExe = ''
)

$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Started = @()
$Token = ''
$MtxUp = $false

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

function Find-MediaMtx {
    # 找 mediamtx.exe：命令行 > 环境变量 > 仓库 tools/ > 本机 D:\cat\tools\ > PATH
    $candidates = @()
    if ($MediaMtxExe) { $candidates += $MediaMtxExe }
    if ($env:MEDIAMTX_EXE) { $candidates += $env:MEDIAMTX_EXE }
    $candidates += (Join-Path $RepoRoot 'tools\mediamtx\mediamtx.exe')
    $candidates += 'D:\cat\tools\mediamtx\mediamtx.exe'
    foreach ($path in $candidates) {
        if ($path -and (Test-Path -LiteralPath $path)) { return (Resolve-Path -LiteralPath $path).Path }
    }
    $cmd = Get-Command 'mediamtx.exe' -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

function Find-Ffmpeg {
    # 找 ffmpeg.exe：命令行 > 环境变量 > PATH > winget 安装目录
    $candidates = @()
    if ($FfmpegExe) { $candidates += $FfmpegExe }
    if ($env:FFMPEG_EXE) { $candidates += $env:FFMPEG_EXE }
    foreach ($name in @('ffmpeg.exe', 'ffmpeg')) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd) { $candidates += $cmd.Source }
    }
    $winget = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
    if (Test-Path -LiteralPath $winget) {
        $candidates += @(Get-ChildItem -LiteralPath $winget -Directory -Filter 'Gyan.FFmpeg*' -ErrorAction SilentlyContinue |
            ForEach-Object { Get-ChildItem -LiteralPath $_.FullName -Directory -Filter 'ffmpeg-*' -ErrorAction SilentlyContinue } |
            ForEach-Object { Join-Path $_.FullName 'bin\ffmpeg.exe' })
    }
    $candidates += 'C:\ffmpeg\bin\ffmpeg.exe'
    foreach ($path in $candidates) {
        if ($path -and (Test-Path -LiteralPath $path)) { return (Resolve-Path -LiteralPath $path).Path }
    }
    return $null
}

function Find-Ffprobe {
    # 找 ffprobe.exe：命令行 > 环境变量 > ffmpeg 同目录 > PATH > winget 安装目录
    $candidates = @()
    if ($FfprobeExe) { $candidates += $FfprobeExe }
    if ($env:FFPROBE_EXE) { $candidates += $env:FFPROBE_EXE }
    $ffmpegFound = Find-Ffmpeg
    if ($ffmpegFound) { $candidates += (Join-Path (Split-Path -Parent $ffmpegFound) 'ffprobe.exe') }
    foreach ($name in @('ffprobe.exe', 'ffprobe')) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd) { $candidates += $cmd.Source }
    }
    $winget = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
    if (Test-Path -LiteralPath $winget) {
        $candidates += @(Get-ChildItem -LiteralPath $winget -Directory -Filter 'Gyan.FFmpeg*' -ErrorAction SilentlyContinue |
            ForEach-Object { Get-ChildItem -LiteralPath $_.FullName -Directory -Filter 'ffmpeg-*' -ErrorAction SilentlyContinue } |
            ForEach-Object { Join-Path $_.FullName 'bin\ffprobe.exe' })
    }
    $candidates += 'C:\ffmpeg\bin\ffprobe.exe'
    foreach ($path in $candidates) {
        if ($path -and (Test-Path -LiteralPath $path)) { return (Resolve-Path -LiteralPath $path).Path }
    }
    return $null
}

function Get-Token([string]$Base, [string]$User, [string]$Pass) {
    $body = @{ username = $User; password = $Pass } | ConvertTo-Json -Compress
    $resp = Invoke-RestMethod -Method Post -Uri "$Base/api/auth/login" `
        -ContentType 'application/json; charset=utf-8' `
        -Body ([Text.Encoding]::UTF8.GetBytes($body)) -TimeoutSec 10
    return $resp.access_token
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

    & python -c 'import httpx' 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Ok 'Python httpx 可导入（media_pipeline 增量登记/cleanup 依赖）'
    } else {
        Write-Warn2 '缺少 Python httpx：请运行 python -m pip install -r scripts\requirements.txt（或 backend\requirements.txt）'
        exit 1
    }

    if (-not $SkipMedia -or -not $SkipRecord) {
        $ffmpegChecked = Find-Ffmpeg
        $ffprobeChecked = Find-Ffprobe
        if ($ffmpegChecked) { Write-Ok "ffmpeg：$ffmpegChecked" }
        else {
            Write-Warn2 '未找到 ffmpeg.exe：请安装 Gyan.FFmpeg（winget install --id Gyan.FFmpeg -e）或用 -FfmpegExe 指定'
            exit 1
        }
        if ($ffprobeChecked) { Write-Ok "ffprobe：$ffprobeChecked" }
        else {
            Write-Warn2 '未找到 ffprobe.exe：请安装 Gyan.FFmpeg（通常与 ffmpeg 同目录）或用 -FfprobeExe 指定'
            exit 1
        }
        $env:FFPROBE_EXE = $ffprobeChecked
    }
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

# ---------------------------------------------------------------- 登录取 token
if (-not $SkipLogin) {
    Write-Step "登录演示账号（$Username）"
    try {
        $Token = Get-Token "http://127.0.0.1:$BackendPort" $Username $Password
        $env:PURRWATCH_TOKEN = $Token
        Write-Ok "已取到 token（$($Token.Length) 字符），已写入环境变量 PURRWATCH_TOKEN"
        Write-Ok '后面调 /api/events、/api/devices、media_pipeline cleanup 都不用再手动带 token'
    } catch {
        Write-Warn2 "登录失败：$($_.Exception.Message)"
        Write-Warn2 "演示账号默认 $Username / $Password，可用 -Username / -Password 覆盖"
    }
}

# ---------------------------------------------------------------- 摄像头 HLS
if (-not $SkipMedia) {
    Write-Step '摄像头 HLS（MediaMTX）'

    $MtxUp = $false
    $MtxExe = Find-MediaMtx
    if ($null -eq $MtxExe) {
        Write-Warn2 '没找到 mediamtx.exe，跳过实时画面（下载见 deploy\README.md 第 2 节，或用 -MediaMtxExe 指定）'
    } elseif (Test-Port 8554 -and (Test-Port 8888)) {
        Write-Ok 'MediaMTX 已在跑（8554/8888），直接复用，不重复启动'
        $MtxUp = $true
    } else {
        $MtxLog = Join-Path $RepoRoot 'storage\test\mtx.out.log'
        $MtxErr = Join-Path $RepoRoot 'storage\test\mtx.err.log'
        $MtxConfig = Join-Path $RepoRoot 'deploy\mediamtx\mediamtx.yml'
        $MtxProcess = Start-Process -FilePath $MtxExe -ArgumentList $MtxConfig `
            -WorkingDirectory $RepoRoot -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput $MtxLog -RedirectStandardError $MtxErr
        $Started += $MtxProcess

        $deadline = (Get-Date).AddSeconds(10)
        while ((Get-Date) -lt $deadline -and -not (Test-Port 8888)) { Start-Sleep -Milliseconds 500 }
        if (Test-Port 8888) {
            Write-Ok "MediaMTX 就绪：RTSP :8554，HLS :8888（配置 deploy\mediamtx\mediamtx.yml）"
            $MtxUp = $true
        } else {
            Write-Warn2 "MediaMTX 没起来，看 $MtxErr"
        }
    }

    if ($MtxUp) {
        $ffmpegPath = Find-Ffmpeg
        $source = if ($MediaSource) { $MediaSource } else { Join-Path $RepoRoot 'storage\test\pattern.mp4' }
        if ($null -eq $ffmpegPath) {
            Write-Warn2 '没找到 ffmpeg（PATH 和 winget 目录都没有），跳过推流；装法：winget install Gyan.FFmpeg，或用 -FfmpegExe 指定'
        } else {
            if (-not (Test-Path -LiteralPath $source)) {
                Write-Warn2 "找不到推流源 $source，尝试生成 120 秒测试视频"
                try {
                    & python 'scripts\media_pipeline.py' testvideo --out $source --duration 120 | Out-Null
                    if (Test-Path -LiteralPath $source) { Write-Ok "已生成测试视频 $source" }
                    else { Write-Warn2 '测试视频生成失败' }
                } catch {
                    Write-Warn2 "测试视频生成失败：$($_.Exception.Message)"
                }
            }
            if (-not (Test-Path -LiteralPath $source)) {
                Write-Warn2 "找不到推流源 $source，跳过推流；可手动运行 python scripts\media_pipeline.py testvideo --out $source --duration 120"
            } else {
                $PushProcess = Start-Process -FilePath $ffmpegPath `
                    -ArgumentList '-hide_banner', '-loglevel', 'warning', '-re', '-stream_loop', '-1', `
                        '-i', $source, '-c', 'copy', '-f', 'rtsp', 'rtsp://127.0.0.1:8554/cam_bowls' `
                    -WorkingDirectory $RepoRoot -PassThru -WindowStyle Hidden `
                    -RedirectStandardOutput (Join-Path $RepoRoot 'storage\test\push.out.log') `
                    -RedirectStandardError (Join-Path $RepoRoot 'storage\test\push.err.log')
                $Started += $PushProcess
                Start-Sleep -Seconds 4
                if ($PushProcess.HasExited) {
                    Write-Warn2 '推流进程已退出，看 storage\test\push.err.log'
                } else {
                    Write-Ok "已推一路测试流到 rtsp://127.0.0.1:8554/cam_bowls（源 $([IO.Path]::GetFileName($source))，循环播放）"
                }
            }
        }
    }
}

# ---------------------------------------------------------------- 自动录像（供回放使用）
if ($MtxUp -and -not $SkipRecord) {
    $RecordToken = if ($Token) { $Token } else { $env:PURRWATCH_TOKEN }
    if (-not $RecordToken) {
        Write-Warn2 '未取到 token，跳过自动录像；回放需要手动运行 scripts\media_pipeline.py record --register'
    } else {
        $RecordDir = Join-Path $RepoRoot 'storage\test'
        New-Item -ItemType Directory -Path $RecordDir -Force | Out-Null
        $RecordOutLog = Join-Path $RecordDir 'record.out.log'
        $RecordErrLog = Join-Path $RecordDir 'record.err.log'
        $recordFfmpeg = Find-Ffmpeg
        $recordFfprobe = Find-Ffprobe
        $recordArgs = @(
            'scripts\media_pipeline.py', 'record',
            '--source', 'rtsp://127.0.0.1:8554/cam_bowls', '--camera-id', 'cam_bowls',
            '--segment', "$RecordSegment", '--duration', "$DemoSeconds",
            '--register-interval', '2',
            '--register', '--token', $RecordToken, '--api-base', "http://127.0.0.1:$BackendPort"
        )
        if ($recordFfmpeg) { $recordArgs += @('--ffmpeg', $recordFfmpeg) }
        if ($recordFfprobe) { $recordArgs += @('--ffprobe', $recordFfprobe) }
        $RecordProcess = Start-Process -FilePath 'python' `
            -ArgumentList $recordArgs `
            -WorkingDirectory $RepoRoot -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput $RecordOutLog -RedirectStandardError $RecordErrLog
        $Started += $RecordProcess
        Write-Ok "自动录像已启动（cam_bowls，每段约 ${RecordSegment}s，分段增量登记到 /api/recordings；总时长 $DemoSeconds 秒）"
    }
}

# ---------------------------------------------------------------- 摄像头心跳
if ($MtxUp) {
    $heartbeatToken = if ($Token) { $Token } else { $env:PURRWATCH_TOKEN }
    if ($heartbeatToken) {
        $HeartbeatProcess = Start-Process -FilePath 'python' `
            -ArgumentList 'scripts\camera_heartbeat.py', '--camera-id', 'cam_bowls', `
                '--api-base', "http://127.0.0.1:$BackendPort", '--interval', '10', '--run-seconds', "$DemoSeconds" `
            -WorkingDirectory $RepoRoot -PassThru -WindowStyle Hidden
        $Started += $HeartbeatProcess
        Write-Ok '摄像头心跳已启动（cam_bowls，每 10 秒；后台离线阈值默认 30 秒）'
    } else {
        Write-Warn2 '未取到 token，跳过摄像头心跳；摄像头约 30 秒后会判定离线'
    }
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
if ($MtxUp) {
    $HlsUrl = 'http://127.0.0.1:8888/cam_bowls/index.m3u8'
    Write-Host "  画面：$HlsUrl" -ForegroundColor White
    try {
        $probe = Invoke-WebRequest -Uri $HlsUrl -UseBasicParsing -TimeoutSec 5
        $text = [Text.Encoding]::UTF8.GetString($probe.Content)
        if ($text -match '#EXTM3U') {
            Write-Ok "HLS 播放列表 200，可直接喂 VLC / hls.js（$($probe.RawContentLength) 字节）"
        } else {
            Write-Warn2 "HLS 返回 200 但不是播放列表，检查推流是否在跑"
        }
    } catch {
        Write-Warn2 "取 $HlsUrl 失败：$($_.Exception.Message)"
    }
}
Write-Host ""
Write-Host "  除 /health、/api/auth/*、/docs 外，接口都要 Bearer token；本脚本已把 token 放进 PURRWATCH_TOKEN" -ForegroundColor DarkGray
Write-Host "  建议演示顺序：实时画面 → 环境页实时数据 → 事件页疑似进食 → 设备页下发指令 → 告警列表" -ForegroundColor DarkGray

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
