"""虚拟智能设备模拟器（空调 / 风扇 / 加湿器 / 出粮器）。

按 docs/contracts/mqtt_topics.md 的智能设备契约运行：

- 启动后向 ``pet/device/{device_id}/state`` 上报 ``online: true`` 与当前状态，并设置
  LWT 遗嘱消息，进程异常退出时由 Broker 代发 ``online: false``。
- 订阅 ``pet/device/{device_id}/command``，收到指令后本地执行、状态更新、
  重新上报状态，再向 ``pet/device/{device_id}/ack`` 返回执行结果。
- 设备不存在于后台 ``devices`` 表时，后台会直接忽略其状态消息（不报错、不入库），
  所以新增虚拟设备前要先和后台确认设备记录。

用法示例：

.. code-block:: text

    python simulator/virtual_devices.py --dry-run            # 只看报文，不连 Broker
    python simulator/virtual_devices.py                      # 全部设备接入 MQTT
    python simulator/virtual_devices.py --devices ac_living  # 只跑空调
    python simulator/virtual_devices.py --fail-ack           # 故意回报执行失败

本机实测（2026-12-24，Mosquitto 2.1.x 在本机 1883）：

.. code-block:: text

    [dev ac_living] connected to 127.0.0.1:1883; online; state={"power": "off", "target_temp_c": 26}
    [dev ac_living] command cmd-fa3b1c9d02 set_temperature -> {"power": "off", "target_temp_c": 24}
    [dev ac_living] ack cmd-fa3b1c9d02 success
"""

import argparse
import json
import os
import sys
import threading
import time
from dataclasses import dataclass, field

DEFAULT_TOPIC_PREFIX = "pet"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 1883
DEFAULT_STATE_INTERVAL = 30.0
DEFAULT_KEEPALIVE = 30
DEFAULT_ACK_DELAY = 0.0
FEEDER_GRAMS_PER_PORTION = 15.0

# 多设备各跑一个线程，日志需要串行化，避免同一行被拆开
_LOG_LOCK = threading.Lock()

# 与 backend/app/seed.py 中的 devices 表保持一致；water_fountain 默认不启用，
# 因为后台目前没有 dispenser_01 这条设备记录。
DEVICE_DEFS = [
    {"device_id": "ac_living", "device_type": "ac", "name": "客厅空调", "state": {"power": "off", "target_temp_c": 26}},
    {"device_id": "fan_living", "device_type": "fan", "name": "客厅风扇", "state": {"power": "off"}},
    {"device_id": "humidifier_living", "device_type": "humidifier", "name": "加湿器", "state": {"power": "off"}},
    {
        "device_id": "feeder_01",
        "device_type": "pet_feeder",
        "name": "智能出粮器",
        "state": {"power": "on", "last_feed_portions": 0},
    },
]

EXTRA_DEVICE_DEFS = [
    {
        "device_id": "dispenser_01",
        "device_type": "water_fountain",
        "name": "智能饮水机",
        "state": {"power": "on", "last_dispense_ml": 0},
    },
]


def _now_ms() -> int:
    return int(time.time() * 1000)


def _log(device_id: str, message: str) -> None:
    with _LOG_LOCK:
        sys.stdout.write(f"[dev {device_id}] {message}\n")
        sys.stdout.flush()


def topics_for(topic_prefix: str, device_id: str) -> dict:
    base = f"{topic_prefix}/device/{device_id}"
    return {
        "state": f"{base}/state",
        "command": f"{base}/command",
        "ack": f"{base}/ack",
    }


def build_state_payload(device_id: str, state: dict, online: bool = True) -> dict:
    return {
        "device_id": device_id,
        "ts_ms": _now_ms(),
        "online": bool(online),
        "state": dict(state),
    }


def build_command_payload(
    device_id: str, command: str, params: dict | None = None, command_id: str | None = None
) -> dict:
    """构造一条设备指令报文，仅用于测试和 dry-run。"""
    return {
        "command_id": command_id or f"cmd-sim-{_now_ms()}",
        "ts_ms": _now_ms(),
        "command": command,
        "params": dict(params or {}),
    }


def build_ack_payload(command_id: str, status: str = "success", message: str = "ok") -> dict:
    return {
        "command_id": command_id,
        "ts_ms": _now_ms(),
        "status": status,
        "message": message,
    }


def apply_command(device_type: str, state: dict, command: str, params: dict | None = None) -> dict:
    """按后台 apply_device_command 的规则更新设备状态。

    与 backend/app/services/device_manager.py 的映射保持一致，未识别指令只记录
    ``last_command``，不报错。
    """
    new_state = dict(state or {})
    params = params or {}
    if command in {"turn_on", "on", "start"}:
        new_state["power"] = "on"
        if device_type == "ac" and "target_temp_c" in params:
            new_state["target_temp_c"] = params["target_temp_c"]
    elif command in {"turn_off", "off", "stop"}:
        new_state["power"] = "off"
    elif command in {"set_temperature", "set_temp"}:
        if "target_temp_c" in params:
            new_state["target_temp_c"] = params["target_temp_c"]
    elif command == "feed" and device_type == "pet_feeder":
        new_state["last_feed_portions"] = params.get("portions", 1)
    elif command in {"dispense_water", "dispense"} and device_type == "water_fountain":
        new_state["last_dispense_ml"] = params.get("amount_ml", 0)
    elif command == "toggle":
        new_state["power"] = "off" if new_state.get("power") == "on" else "on"
    else:
        new_state["last_command"] = command
    return new_state


def parse_command(raw: str | bytes) -> tuple[str, str, dict]:
    """解析后台下发的指令，返回 (command_id, command, params)。非法报文抛 ValueError。"""
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("payload is not valid UTF-8") from exc
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("payload is not valid JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("payload is not a JSON object")
    command_id = str(data.get("command_id") or "")
    command = str(data.get("command") or "")
    if not command_id:
        raise ValueError("missing command_id")
    if not command:
        raise ValueError("missing command")
    params = data.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise ValueError("params must be a JSON object")
    return command_id, command, params


@dataclass
class VirtualDevice:
    device_id: str
    device_type: str
    name: str
    state: dict = field(default_factory=dict)
    online: bool = True
    lock: threading.Lock = field(default_factory=threading.Lock)


def _ack_for(device_type: str, command: str, params: dict, fail: bool, fail_command: str | None) -> tuple[str, str]:
    if fail or (fail_command and command == fail_command):
        return "failed", f"simulated failure for {command}"
    if command == "feed" and device_type == "pet_feeder":
        portions = params.get("portions", 1)
        try:
            grams = round(float(portions) * FEEDER_GRAMS_PER_PORTION, 1)
        except (TypeError, ValueError):
            return "success", f"分粮 {portions} 份"
        return "success", f"分粮 {portions} 份（{grams:g} g）"
    if command in {"dispense_water", "dispense"} and device_type == "water_fountain":
        return "success", f"出水 {params.get('amount_ml', 0)} ml"
    if command in {"turn_on", "on", "start"}:
        if device_type == "ac" and params.get("target_temp_c") is not None:
            return "success", f"已开机，目标温度 {params.get('target_temp_c')}℃"
        return "success", "已开机"
    if command in {"turn_off", "off", "stop"}:
        return "success", "已关机"
    if command in {"set_temperature", "set_temp"}:
        return "success", f"目标温度 {params.get('target_temp_c')}℃"
    if command == "toggle":
        return "success", "已切换"
    return "success", "ok"


def _run_device(device: VirtualDevice, args: argparse.Namespace, stop_event: threading.Event) -> None:
    import paho.mqtt.client as mqtt

    topics = topics_for(args.topic_prefix, device.device_id)
    # LWT 报文在连接时定死，用当前状态快照 + online=false
    lwt_payload = json.dumps(build_state_payload(device.device_id, device.state, online=False), ensure_ascii=False)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"purrwatch-vdev-{device.device_id}")
    client.will_set(topics["state"], lwt_payload, qos=1)

    def on_connect(client, userdata, flags, reason_code, properties=None):
        if reason_code != 0:
            _log(device.device_id, f"connect failed: {reason_code}")
            return
        client.subscribe(topics["command"], qos=1)
        publish_state()
        _log(device.device_id, f"connected to {args.host}:{args.port}; online; subscribed {topics['command']}")

    def publish_state():
        with device.lock:
            payload = build_state_payload(device.device_id, device.state, online=device.online)
        client.publish(topics["state"], json.dumps(payload, ensure_ascii=False), qos=1)
        return payload

    def on_message(client, userdata, message):
        try:
            command_id, command, params = parse_command(message.payload)
        except ValueError as exc:
            _log(device.device_id, f"ignore invalid command: {exc}")
            return
        if not device.online:
            _log(device.device_id, f"ignore {command} ({command_id}): device marked offline")
            return
        with device.lock:
            device.state = apply_command(device.device_type, device.state, command, params)
        _log(device.device_id, f"command {command_id} {command} -> {json.dumps(device.state, ensure_ascii=False)}")
        publish_state()
        if args.ack_delay > 0:
            time.sleep(args.ack_delay)
        status, message = _ack_for(device.device_type, command, params, args.fail_ack, args.fail_command)
        ack = build_ack_payload(command_id, status, message)
        client.publish(topics["ack"], json.dumps(ack, ensure_ascii=False), qos=1)
        _log(device.device_id, f"ack {command_id} {status}")

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(args.host, args.port, keepalive=args.keepalive)
    client.loop_start()

    next_state_ts = time.time() + args.state_interval
    while not stop_event.is_set():
        if args.state_interval > 0 and time.time() >= next_state_ts:
            publish_state()
            next_state_ts = time.time() + args.state_interval
        stop_event.wait(0.2)

    if device.online:
        publish_state_offline = build_state_payload(device.device_id, device.state, online=False)
        client.publish(topics["state"], json.dumps(publish_state_offline, ensure_ascii=False), qos=1)
    time.sleep(0.2)
    client.loop_stop()
    client.disconnect()


def _print_dry_run(devices: list[dict]) -> None:
    for device in devices:
        print(json.dumps(build_state_payload(device["device_id"], device["state"]), ensure_ascii=False))
    command = build_command_payload(devices[0]["device_id"], "turn_on", {"target_temp_c": 26})
    print(json.dumps(command, ensure_ascii=False))
    print(json.dumps(build_ack_payload(command["command_id"]), ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PurrWatch 虚拟智能设备模拟器")
    parser.add_argument("--host", default=os.environ.get("PURRWATCH_MQTT_HOST", DEFAULT_HOST))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PURRWATCH_MQTT_PORT", DEFAULT_PORT)))
    parser.add_argument("--topic-prefix", default=DEFAULT_TOPIC_PREFIX)
    parser.add_argument("--devices", default="", help="逗号分隔的 device_id，默认全部启用")
    parser.add_argument(
        "--include-water-fountain",
        action="store_true",
        help="额外启用 dispenser_01（后台暂无该设备记录，状态会被忽略）",
    )
    parser.add_argument(
        "--state-interval",
        type=float,
        default=DEFAULT_STATE_INTERVAL,
        help="状态重发周期（秒），0 表示只在启动和指令后上报",
    )
    parser.add_argument("--keepalive", type=int, default=DEFAULT_KEEPALIVE)
    parser.add_argument("--ack-delay", type=float, default=DEFAULT_ACK_DELAY, help="ack 延迟（秒），用于测超时")
    parser.add_argument("--fail-ack", action="store_true", help="所有指令都回报 failed")
    parser.add_argument("--fail-command", default="", help="只让指定指令回报 failed")
    parser.add_argument("--offline", action="store_true", help="上报离线且不响应指令，用于测离线告警")
    parser.add_argument("--run-seconds", type=float, default=0.0, help="运行指定秒数后正常退出（0 不限）")
    parser.add_argument("--dry-run", action="store_true", help="只打印示例报文，不连 Broker")
    args = parser.parse_args(argv)

    defs = list(DEVICE_DEFS)
    if args.include_water_fountain:
        defs.extend(EXTRA_DEVICE_DEFS)
    if args.devices.strip():
        wanted = {item.strip() for item in args.devices.split(",") if item.strip()}
        defs = [item for item in defs if item["device_id"] in wanted]
        missing = wanted - {item["device_id"] for item in defs}
        if missing:
            print(f"unknown device id: {', '.join(sorted(missing))}", file=sys.stderr)
            return 2
    if not defs:
        print("no device selected", file=sys.stderr)
        return 2

    if args.dry_run:
        _print_dry_run(defs)
        return 0

    try:
        import paho.mqtt.client  # noqa: F401
    except ImportError:
        print('missing dependency: python -m pip install "paho-mqtt>=2.1"', file=sys.stderr)
        return 1

    devices = [
        VirtualDevice(
            device_id=item["device_id"],
            device_type=item["device_type"],
            name=item["name"],
            state=dict(item["state"]),
            online=not args.offline,
        )
        for item in defs
    ]

    stop_event = threading.Event()
    threads = []
    for device in devices:
        thread = threading.Thread(target=_run_device, args=(device, args, stop_event), daemon=True)
        thread.start()
        threads.append(thread)

    started = time.time()
    try:
        while any(thread.is_alive() for thread in threads):
            if args.run_seconds > 0 and time.time() - started >= args.run_seconds:
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        for thread in threads:
            thread.join(timeout=2.0)

    print(f"[vdev] stopped {len(devices)} device(s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
