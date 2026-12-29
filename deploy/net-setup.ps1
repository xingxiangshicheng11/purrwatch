# 局域网接入与校时一键配置（分工 4.5-3 / 4.5-5）
#
# 做的事（都要管理员权限）：
#   1. 自动定位 mosquitto.conf（或 -MosquittoConf 指定），备份后补上 `listener 1883 0.0.0.0`（没有才补，不重写别人的配置）
#   2. 重启 mosquitto 服务让 listener 生效
#   3. 加 Windows 防火墙入站规则，放通 TCP 1883（板子从 WiFi 连进来要过这一关）
#   4. 顺手 w32tm /resync /force 校时（时间偏差会让回放时间轴错位）
#   5. 用 scripts\net_check.py 复检一遍
#
# 用法（管理员 PowerShell）：
#   pwsh -ExecutionPolicy Bypass -File deploy\net-setup.ps1
#   pwsh -ExecutionPolicy Bypass -File deploy\net-setup.ps1 -SkipFirewall -SkipTimeSync

param(
    [string]$MosquittoConf = '',
    [int]$Port = 1883,
    [switch]$SkipFirewall,
    [switch]$SkipTimeSync,
    [string]$RuleName = 'PurrWatch MQTT 1883'
)

$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "=== $Text ===" -ForegroundColor Cyan
}
function Write-Ok([string]$Text) { Write-Host "  [OK] $Text" -ForegroundColor Green }
function Write-Warn2([string]$Text) { Write-Host "  [!!] $Text" -ForegroundColor Yellow }

# ---------------------------------------------------------------- 权限
Write-Step '检查管理员权限'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Warn2 '当前不是管理员，改不了服务配置和防火墙。'
    Write-Warn2 '右键 PowerShell → 以管理员身份运行，再执行：pwsh -ExecutionPolicy Bypass -File deploy\net-setup.ps1'
    exit 1
}
Write-Ok "管理员：$($identity.Name)"

# ---------------------------------------------------------------- listener
if (-not $MosquittoConf) {
    if ($env:PURRWATCH_MOSQUITTO_CONF) {
        $MosquittoConf = $env:PURRWATCH_MOSQUITTO_CONF
    } else {
        $candidates = @()
        $mosqCmd = Get-Command 'mosquitto.exe' -ErrorAction SilentlyContinue
        if ($mosqCmd) { $candidates += (Join-Path (Split-Path -Parent $mosqCmd.Source) 'mosquitto.conf') }
        $candidates += (Join-Path $env:ProgramFiles 'mosquitto\mosquitto.conf')
        $candidates += (Join-Path $env:ProgramData 'mosquitto\mosquitto.conf')
        foreach ($item in $candidates) {
            if ($item -and (Test-Path -LiteralPath $item)) { $MosquittoConf = $item; break }
        }
    }
}
Write-Step "Mosquitto listener（$MosquittoConf）"
if (-not (Test-Path -LiteralPath $MosquittoConf)) {
    Write-Warn2 "找不到 $MosquittoConf，用 -MosquittoConf 指定实际路径"
    exit 1
}

$content = [IO.File]::ReadAllText($MosquittoConf)
$hasListener = ($content -split "`n" | Where-Object { $_ -match '^\s*listener\s' }).Count -gt 0
if ($hasListener) {
    Write-Ok '配置里已有 listener 行，不改（避免覆盖别人调过的设置）'
} else {
    $backup = "$MosquittoConf.bak-$((Get-Date).ToString('yyyyMMdd-HHmmss'))"
    Copy-Item -LiteralPath $MosquittoConf -Destination $backup
    Write-Ok "已备份到 $backup"

    $appendLines = @('', '# PurrWatch: 允许局域网设备（ESP32-C3）接入，由 deploy\net-setup.ps1 追加', "listener $Port 0.0.0.0")
    if ($content -notmatch '(?m)^\s*allow_anonymous\s') { $appendLines += 'allow_anonymous true' }
    [IO.File]::AppendAllText($MosquittoConf, (($appendLines -join "`r`n") + "`r`n"), [Text.UTF8Encoding]::new($false))
    Write-Ok "已追加 listener $Port 0.0.0.0"
}

$svc = Get-Service mosquitto -ErrorAction SilentlyContinue
if ($null -eq $svc) {
    Write-Warn2 '找不到 mosquitto 服务，跳过重启（手动跑 mosquitto.exe 时改完配置自己要重启）'
} else {
    Restart-Service mosquitto -Force
    Start-Sleep -Seconds 2
    Write-Ok "mosquitto 服务已重启，状态 $((Get-Service mosquitto).Status)"
}

$listen = & 'C:\Windows\System32\netstat.exe' -ano | Select-String ":$Port" | Where-Object { $_.Line -match 'LISTENING' }
$listenAddrs = ($listen | ForEach-Object { ($_.Line -split '\s+')[2] } | Sort-Object -Unique) -join ', '
Write-Ok "当前监听：$listenAddrs"

# ---------------------------------------------------------------- 防火墙
if ($SkipFirewall) {
    Write-Warn2 '-SkipFirewall：跳过防火墙规则'
} else {
    Write-Step "防火墙入站规则（TCP $Port）"
    $existing = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
    if ($existing) {
        Write-Ok "规则已存在：$RuleName"
    } else {
        New-NetFirewallRule -DisplayName $RuleName -Direction Inbound -Protocol TCP `
            -LocalPort $Port -Action Allow -Profile Any | Out-Null
        Write-Ok "已新增规则：$RuleName（TCP $Port 入站放通）"
    }
}

# ---------------------------------------------------------------- 校时
if ($SkipTimeSync) {
    Write-Warn2 '-SkipTimeSync：跳过校时'
} else {
    Write-Step '系统校时'
    try {
        & 'C:\Windows\System32\w32tm.exe' /resync /force 2>&1 | Out-String | Write-Host
        Write-Ok 'w32tm /resync /force 已执行'
    } catch {
        Write-Warn2 "校时失败：$($_.Exception.Message)（时间服务没开就先 net start w32time）"
    }
}

# ---------------------------------------------------------------- 复检
Write-Step '复检'
& python (Join-Path $RepoRoot 'scripts\net_check.py') --port $Port
$code = $LASTEXITCODE
if ($code -eq 0) { Write-Ok 'net_check 全部通过' } elseif ($code -eq 2) { Write-Warn2 'net_check 有项无法判定（多为 NTP 被挡）' } else { Write-Warn2 'net_check 仍有不通过项，按上面提示处理' }

Write-Host ""
Write-Host "  板子连法：WiFi 指向本机热点/路由器，MQTT 地址填本机局域网 IP，端口 $Port" -ForegroundColor DarkGray
