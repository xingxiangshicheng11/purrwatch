"""局域网接入与时间同步自检（分工 4.5-3 / 4.5-5）。

检查四件事，全部是本机能实测的，不猜：

1. Broker 活着：127.0.0.1:1883 能连；
2. Broker 对外开放：监听地址不能只有 127.0.0.1（Mosquitto 2.x 没写 listener 时就是只监听本机，
   ESP32-C3 从热点连进来会被 ECONNREFUSED）；
3. 用本机局域网 IP 连 1883 成功（模拟板子走 WiFi 的那一跳）；
4. 系统时间与 NTP 偏差（默认阈值 2 秒，事件时间轴对不齐就会"回放跳错位置"）。

用法：
    python scripts/net_check.py
    python scripts/net_check.py --lan-ip 10.61.230.99 --json storage/test/net_check.json

退出码：0 全通过；1 有检查不通过；2 只有无法判定（例如 NTP 被校园网挡了 UDP 123）。
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import struct
import subprocess
import sys
import time

LOOPBACK = "127.0.0.1"
LINK_LOCAL = "169.254."
VIRTUAL_HINTS = ("ve", "vethernet", "wsl", "hyper", "virtual", "tap", "vpn", "loopback")
NTP_SERVERS = ("ntp.aliyun.com", "ntp.tencent.com", "pool.ntp.org")
NTP_EPOCH_DELTA = 2208988800  # 1900-01-01 到 1970-01-01 的秒数


def parse_listening(text: str, port: int) -> list[str]:
    """从 netstat 文本里挑出目标端口的 LISTENING 本地地址，去重保序。"""
    addresses: list[str] = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 4 or parts[0].upper() != "TCP" or parts[3].upper() != "LISTENING":
            continue
        local = parts[1]
        if not local.endswith(f":{port}"):
            continue
        addr = local[: -len(f":{port}")]
        if addr not in addresses:
            addresses.append(addr)
    return addresses


def netstat_listening(port: int) -> list[str]:
    """取本机 LISTENING 地址。

    netstat 表头是中文（"活动连接"），控制台代码页是 GBK 时按 utf-8 解码会直接抛
    UnicodeDecodeError，subprocess 拿到的 stdout 变成 None。这里收字节自己解码：
    先试 utf-8，失败退回 mbcs（Windows ANSI 代码页），再失败用 replace 兜底。
    """
    try:
        result = subprocess.run(["netstat", "-ano"], capture_output=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return []
    raw = result.stdout or b""
    for encoding in ("utf-8", "mbcs"):
        try:
            return parse_listening(raw.decode(encoding), port)
        except (UnicodeDecodeError, LookupError):
            continue
    return parse_listening(raw.decode("utf-8", errors="replace"), port)


def local_ipv4() -> list[str]:
    """本机非回环、非链路本地 IPv4；WSL/Hyper-V 虚拟网卡排在后面（它们连不上板子）。"""
    try:
        infos = socket.getaddrinfo(socket.gethostname(), 0, socket.AF_INET)
    except OSError:
        return []
    candidates = sorted({info[4][0] for info in infos})
    real = [ip for ip in candidates if not ip.startswith(LOOPBACK) and not ip.startswith(LINK_LOCAL)]
    return sorted(real, key=lambda ip: any(hint in ip for hint in VIRTUAL_HINTS))


def can_connect(host: str, port: int, timeout: float = 3.0) -> tuple[bool, str]:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, "connected"
    except OSError as exc:
        return False, f"{type(exc).__name__}: {exc}"


def ntp_offset(server: str, timeout: float = 3.0) -> float | None:
    """发一次 SNTP 请求，返回 本机时间 - 服务器时间 的偏移（秒）。取不到返回 None。"""
    packet = b"\x1b" + 47 * b"\0"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sent = time.time()
            sock.sendto(packet, (server, 123))
            payload, _ = sock.recvfrom(64)
            received = time.time()
    except OSError:
        return None
    if len(payload) < 48:
        return None
    transmit = struct.unpack("!I", payload[40:44])[0] - NTP_EPOCH_DELTA
    if transmit <= 0:
        return None
    server_mid = transmit + (received - sent) / 2
    return (sent + received) / 2 - server_mid


def w32time_state() -> str:
    """Windows 时间服务状态；非 Windows 或取不到时返回说明字符串。"""
    if os.name != "nt":
        return "非 Windows，跳过 w32time"
    try:
        result = subprocess.run(["w32tm", "/query", "/status"], capture_output=True, timeout=15, check=False)
    except (OSError, subprocess.SubprocessError):
        return "w32tm 调用失败"
    text = (result.stdout or b"").decode("gbk", errors="replace")
    if result.returncode != 0:
        err = (result.stderr or b"").decode("gbk", errors="replace").strip()
        return f"w32time 未运行/未配置（{err or 'returncode ' + str(result.returncode)}）"
    for line in text.splitlines():
        if "Source" in line or "来源" in line:
            return line.strip()
    return "w32time 已运行（未取到时间源行）"


def build_report(port: int, lan_ip: str | None, ntp_max_offset: float) -> dict:
    report: dict = {"port": port, "checks": [], "local_ips": local_ipv4()}

    listen_addrs = netstat_listening(port)
    report["listening"] = listen_addrs

    alive, detail = can_connect(LOOPBACK, port)
    report["checks"].append(
        {
            "name": "broker 存活（127.0.0.1）",
            "status": "pass" if alive else "fail",
            "detail": detail,
            "fix": "" if alive else "先起 Mosquitto：net start mosquitto",
        }
    )

    exposed = any(addr in ("0.0.0.0", "*") for addr in listen_addrs)
    report["checks"].append(
        {
            "name": "Broker 对外开放（监听 0.0.0.0）",
            "status": "pass" if exposed else "fail",
            "detail": f"监听地址 {listen_addrs or ['未监听']}",
            "fix": ""
            if exposed
            else "Mosquitto 2.x 没写 listener 就只监听 127.0.0.1：在 mosquitto.conf 加 `listener 1883 0.0.0.0` 后重启服务",
        }
    )

    target_ip = lan_ip
    if not target_ip:
        ips = report["local_ips"]
        target_ip = ips[0] if ips else ""
    report["target_ip"] = target_ip
    if target_ip:
        ok, detail = can_connect(target_ip, port)
        report["checks"].append(
            {
                "name": f"局域网 IP 连 {port}（{target_ip}）",
                "status": "pass" if ok else "fail",
                "detail": detail,
                "fix": ""
                if ok
                else "同上：确认 listener 是 0.0.0.0，且 Windows 防火墙放通入站 1883（deploy\\net-setup.ps1）",
            }
        )
    else:
        report["checks"].append({"name": "局域网 IP 连 1883", "status": "unknown", "detail": "没找到局域网 IPv4"})

    offset = None
    used_server = ""
    for server in NTP_SERVERS:
        offset = ntp_offset(server)
        if offset is not None:
            used_server = server
            break
    if offset is None:
        report["checks"].append(
            {
                "name": "系统时间与 NTP 偏差",
                "status": "unknown",
                "detail": "UDP 123 拿不到应答（校园网常挡），无法判定",
                "fix": "换能出网的网络，或手动校时：w32tm /resync /force",
            }
        )
    else:
        within = abs(offset) <= ntp_max_offset
        report["checks"].append(
            {
                "name": f"系统时间与 NTP 偏差（{used_server}）",
                "status": "pass" if within else "fail",
                "detail": f"偏差 {offset:+.3f} 秒，阈值 {ntp_max_offset} 秒",
                "fix": "" if within else "校时：w32tm /resync /force，或在设置里打开自动同步",
            }
        )
    report["ntp_offset_s"] = None if offset is None else round(offset, 3)
    report["w32time"] = w32time_state()
    return report


def print_report(report: dict) -> None:
    print(f"端口 {report['port']}，监听地址 {report['listening']}，本机 IPv4 {report['local_ips']}")
    for check in report["checks"]:
        mark = {"pass": "OK", "fail": "FAIL", "unknown": "??"}[check["status"]]
        print(f"  [{mark}] {check['name']}：{check['detail']}")
        if check["fix"]:
            print(f"        处理：{check['fix']}")
    print(f"  [i] w32time：{report['w32time']}")


def main() -> int:
    parser = argparse.ArgumentParser(description="局域网接入与时间同步自检")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--lan-ip", default="", help="指定用哪个本机 IP 连；默认自动挑")
    parser.add_argument("--ntp-max-offset", type=float, default=2.0, help="允许的时间偏差秒数，默认 2")
    parser.add_argument("--json", default="", help="把结果写入指定 json 文件")
    args = parser.parse_args()

    report = build_report(args.port, args.lan_ip or None, args.ntp_max_offset)
    print_report(report)
    if args.json:
        from pathlib import Path

        path = Path(args.json)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[ok] 报告写入 {path}")

    statuses = {check["status"] for check in report["checks"]}
    if "fail" in statuses:
        return 1
    if "unknown" in statuses:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
