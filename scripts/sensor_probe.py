"""传感器节点上报探针：压在 Broker 上实时盯一块真板子。

用途：郭碧洳烧板子做 N4/N5 联调时，不用在旁边盯 ``mosquitto_sub`` 滚屏，
直接跑本脚本，它会把每一帧报文解析成一行人能看懂的日志，最后给一份
**可写进测试报告的判定**（帧数、间隔、缺字段、时间戳回退、在线状态）。

判定依据来自 ``docs/contracts/mqtt_topics.md``：

- ``pet/sensor/{node}/telemetry``  平时约 1Hz，``focus`` 5～10Hz
- ``pet/sensor/{node}/status``     连接发 ``online:true``，LWT 发 ``online:false``
- 温湿度节点（``env-01``）``food_g``/``water_g`` 必须是 ``null``
- ``illuminance`` / ``pir_motion`` / ``smoke_mv`` / ``smoke_alarm`` 为可选字段

示例（PowerShell）::

    python scripts/sensor_probe.py --node env-01 --duration 60
    python scripts/sensor_probe.py --node env-01 --duration 30 --expect illuminance,pir_motion
    python scripts/sensor_probe.py --node env-01 --duration 20 --json storage/test/env01_probe.json

退出码：0 = 通过，1 = 有问题（无帧 / 缺必填字段 / 时间戳回退 / 长时间断流）。
"""

import argparse
import json
import sys
import time
from typing import Any

import paho.mqtt.client as mqtt

BASE_FIELDS = ["node_id", "ts_ms", "sampling_mode"]

FIELD_LABELS = {
    "temp_c": "温度",
    "humidity": "湿度",
    "illuminance": "光照",
    "pir_motion": "PIR",
    "smoke_mv": "烟感mV",
    "smoke_alarm": "烟雾报警",
    "food_g": "食盆",
    "water_g": "水盆",
}


def format_frame(payload: dict[str, Any]) -> str:
    """把一帧遥测压成一行便于扫视的日志。"""
    parts = []
    if payload.get("temp_c") is not None:
        parts.append(f"温度={payload['temp_c']}C")
    if payload.get("humidity") is not None:
        parts.append(f"湿度={payload['humidity']}%")
    if payload.get("illuminance") is not None:
        parts.append(f"光照={payload['illuminance']}lux")
    if payload.get("pir_motion") is not None:
        parts.append(f"PIR={'MOTION' if payload['pir_motion'] else 'IDLE'}")
    if payload.get("smoke_mv") is not None:
        parts.append(f"烟感={payload['smoke_mv']}mV")
    if payload.get("smoke_alarm"):
        parts.append("烟雾报警=TRUE")
    parts.append(f"mode={payload.get('sampling_mode')}")
    return " ".join(parts)


def check_frame(payload: dict[str, Any], expect: list[str]) -> list[str]:
    """返回这一帧缺了哪些字段（只查必填 + 用户指定的期望字段）。"""
    missing = [name for name in BASE_FIELDS if name not in payload]
    for name in expect:
        if payload.get(name) is None:
            missing.append(name)
    return missing


def summarize(frames: list[dict[str, Any]], statuses: list[dict[str, Any]], expect: list[str]) -> dict[str, Any]:
    """汇总一次探测结果，字段全部基于实际收到的报文，算不出来就留 None。"""
    result: dict[str, Any] = {
        "frames": len(frames),
        "statuses": len(statuses),
        "first_ts_ms": frames[0].get("ts_ms") if frames else None,
        "last_ts_ms": frames[-1].get("ts_ms") if frames else None,
        "median_interval_ms": None,
        "max_gap_ms": None,
        "ts_regressions": 0,
        "missing_fields": [],
    }
    if len(frames) >= 2:
        deltas = [
            int(b["ts_ms"]) - int(a["ts_ms"]) for a, b in zip(frames, frames[1:]) if "ts_ms" in a and "ts_ms" in b
        ]
        if deltas:
            deltas_sorted = sorted(deltas)
            result["median_interval_ms"] = deltas_sorted[len(deltas_sorted) // 2]
            result["max_gap_ms"] = deltas_sorted[-1]
            result["ts_regressions"] = sum(1 for delta in deltas if delta < 0)
    seen: set[str] = set()
    for frame in frames:
        for name in check_frame(frame, expect):
            seen.add(name)
    result["missing_fields"] = sorted(seen)
    return result


def verdict(summary: dict[str, Any], expect: list[str]) -> tuple[bool, list[str]]:
    """把汇总结果转成通过/不通过与原因列表。"""
    problems: list[str] = []
    if summary["frames"] == 0:
        problems.append("整段探测没收到任何遥测帧（Broker 地址、主题、节点是否上线都要查）")
    else:
        span_ms = (summary["last_ts_ms"] or 0) - (summary["first_ts_ms"] or 0)
        if summary["frames"] >= 2 and span_ms > 0:
            rate = (summary["frames"] - 1) / (span_ms / 1000.0)
            if rate < 0.8:
                problems.append(f"上报频率 {rate:.2f} 帧/秒，低于契约的约 1Hz")
        elif summary["frames"] >= 2:
            problems.append(f"只收到 {summary['frames']} 帧且时间戳没有推进，无法判断频率")
        else:
            problems.append(f"只收到 {summary['frames']} 帧，样本太少，无法判断频率")
        if summary["missing_fields"]:
            problems.append("缺字段：" + "、".join(summary["missing_fields"]))
        if summary["ts_regressions"]:
            problems.append(f"时间戳回退 {summary['ts_regressions']} 次（SNTP 对时或 ts 生成有问题）")
        if summary["max_gap_ms"] is not None and summary["max_gap_ms"] > 3000:
            problems.append(f"最大间隔 {summary['max_gap_ms']}ms，出现断流（阈值 3000ms）")
    if summary["statuses"] == 0:
        problems.append("没收到 status 报文（上线状态和 LWT 离线都依赖它）")
    return (not problems, problems)


def parse_expect(raw: str) -> list[str]:
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def run(args: argparse.Namespace) -> int:
    telemetry_topic = f"pet/sensor/{args.node}/telemetry"
    status_topic = f"pet/sensor/{args.node}/status"
    frames: list[dict[str, Any]] = []
    statuses: list[dict[str, Any]] = []
    expect = parse_expect(args.expect)

    def on_connect(client: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any = None) -> None:
        print(f"[probe] 已连上 Broker {args.host}:{args.port}，订阅 {telemetry_topic} / {status_topic}")
        client.subscribe([(telemetry_topic, 0), (status_topic, 1)])

    def on_message(client: mqtt.Client, userdata: Any, message: mqtt.MQTTMessage) -> None:
        try:
            payload = json.loads(message.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            print(f"[probe] 报文不是合法 JSON（{exc}）：{message.payload[:80]!r}")
            return
        if message.topic.endswith("/status"):
            statuses.append(payload)
            state = "在线" if payload.get("online") else "离线"
            print(f"[probe] status {state} ts_ms={payload.get('ts_ms')}")
            return
        frames.append(payload)
        print(f"[probe] #{len(frames):03d} {format_frame(payload)}")
        missing = check_frame(payload, expect)
        if missing:
            print(f"[probe]   ↑ 这一帧缺字段：{'、'.join(missing)}")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"purrwatch-probe-{args.node}")
    client.on_connect = on_connect
    client.on_message = on_message
    try:
        client.connect(args.host, args.port, 30)
    except OSError as exc:
        print(f"[probe] 连不上 Broker {args.host}:{args.port}（{exc}）", file=sys.stderr)
        return 2

    started = time.monotonic()
    client.loop_start()
    try:
        while time.monotonic() - started < args.duration:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("[probe] 手动中断，按已收到的数据出结论")
    client.loop_stop()
    client.disconnect()

    elapsed = max(time.monotonic() - started, 0.1)
    summary = summarize(frames, statuses, expect)
    ok, problems = verdict(summary, expect)

    print("\n========== 探测结论 ==========")
    print(f"节点：{args.node}   时长：{elapsed:.1f}s")
    print(f"遥测帧：{summary['frames']}   状态帧：{summary['statuses']}")
    if summary["median_interval_ms"] is not None:
        print(
            f"间隔中位数：{summary['median_interval_ms']}ms   最大间隔：{summary['max_gap_ms']}ms"
            f"   时间戳回退：{summary['ts_regressions']} 次"
        )
    print("判定：" + ("通过" if ok else "不通过"))
    for problem in problems:
        print("  - " + problem)

    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(
                {"node": args.node, "duration_s": round(elapsed, 1), "expect": expect, "pass": ok, "problems": problems}
                | summary,
                handle,
                ensure_ascii=False,
                indent=2,
            )
        print(f"结果已写入 {args.json}")

    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="传感器节点上报探针（真板联调验收用）")
    parser.add_argument("--host", default="127.0.0.1", help="Broker 地址，默认 127.0.0.1")
    parser.add_argument("--port", type=int, default=1883, help="Broker 端口，默认 1883")
    parser.add_argument("--node", default="env-01", help="节点编号，真板为 env-01")
    parser.add_argument("--duration", type=float, default=30.0, help="探测时长（秒），默认 30")
    parser.add_argument("--expect", default="", help="额外要求存在的字段，逗号分隔，如 illuminance,pir_motion")
    parser.add_argument("--json", default="", help="把结果写入指定 json 文件")
    return parser


def main() -> int:
    return run(build_parser().parse_args())


if __name__ == "__main__":
    sys.exit(main())
