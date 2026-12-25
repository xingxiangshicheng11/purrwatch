"""虚拟 AI 事件发生器：模拟 ai-service 往 MQTT 灌 ``pet/ai/*`` 报文。

用途：没有摄像头和 AI 推理服务时，验证后台的事件融合、活动记录、告警链路。
报文严格按 ``docs/contracts/mqtt_topics.md`` 的 AI zone / AI event 两节构造。

场景说明：

- ``feed``：猫进入食物区 → 期间称重下降 → 离开，后台应融合出 ``suspected_eating`` 事件
- ``drink``：同上，换成饮水区与 ``suspected_drinking``
- ``forbidden``：进入禁区后离开 → ``zone_intrusion`` 事件 + "进入禁区"告警
- ``multi-cat``：两只不同 track 的猫同时进食物区且身份不确定 → 两条 ``identity=uncertain`` 的活动记录
- ``anomaly``：直接上报异常事件（默认 ``anomaly_cat_conflict``）→ 告警
- ``smoke``：烟感节点单独上报 ``smoke_mv`` 超阈值 → critical「烟雾异常」告警 + ``anomaly_smoke`` 事件
- ``tracking``：按 2~5 FPS 推实时检测框 ``pet/ai/{camera}/tracking``，供实时监控页画框

用法：

.. code-block:: text

    python simulator/ai_event_sim.py --scenario feed
    python simulator/ai_event_sim.py --scenario multi-cat --camera-id e2e-cam
    python simulator/ai_event_sim.py --scenario anomaly --event-type zone_intrusion
    python simulator/ai_event_sim.py --scenario smoke --node-id smoke-01
    python simulator/ai_event_sim.py --scenario tracking --step-delay 0.3
    python simulator/ai_event_sim.py --scenario feed --dry-run
"""

import argparse
import json
import os
import sys
import time
import uuid

DEFAULT_TOPIC_PREFIX = "pet"
DEFAULT_CAMERA_ID = "cam_bowls"
DEFAULT_NODE_ID = "bowls-01"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 1883


def _now_ms() -> int:
    return int(time.time() * 1000)


def build_zone_payload(
    camera_id: str,
    zone: str,
    state: str,
    track_id: int = 1,
    cat_id: str | None = None,
    identity: str = "uncertain",
    confidence: float = 0.85,
    ts_ms: int | None = None,
) -> dict:
    return {
        "camera_id": camera_id,
        "ts_ms": ts_ms if ts_ms is not None else _now_ms(),
        "zone": zone,
        "state": state,
        "track_id": track_id,
        "cat_id": cat_id,
        "identity": identity,
        "confidence": confidence,
    }


def build_telemetry_payload(
    node_id: str,
    food_g: float,
    water_g: float,
    temp_c: float = 24.5,
    humidity: float = 52.0,
    ts_ms: int | None = None,
) -> dict:
    return {
        "node_id": node_id,
        "ts_ms": ts_ms if ts_ms is not None else _now_ms(),
        "food_g": round(food_g, 1),
        "water_g": round(water_g, 1),
        "temp_c": temp_c,
        "humidity": humidity,
        "sampling_mode": "normal",
    }


def build_event_payload(
    camera_id: str,
    event_type: str,
    category: str,
    cat_id: str | None = None,
    identity: str = "uncertain",
    confidence: float = 0.82,
    duration_s: float = 60.0,
    weight_change_g: float | None = None,
    event_id: str | None = None,
) -> dict:
    now = _now_ms()
    start = now - int(duration_s * 1000)
    return {
        "event_id": event_id or f"evt-{uuid.uuid4().hex[:10]}",
        "camera_id": camera_id,
        "ts_ms": now,
        "event_type": event_type,
        "category": category,
        "cat_id": cat_id,
        "identity": identity,
        "confidence": confidence,
        "start_ts_ms": start,
        "end_ts_ms": now,
        "weight_change_g": weight_change_g,
        "meta": {"duration_s": duration_s},
    }


def build_smoke_payload(
    node_id: str,
    smoke_mv: float = 1800.0,
    smoke_alarm: bool = True,
    ts_ms: int | None = None,
) -> dict:
    """烟感节点报文：只带 node_id/ts_ms/烟感字段，其余字段按契约可缺省。"""
    return {
        "node_id": node_id,
        "ts_ms": ts_ms if ts_ms is not None else _now_ms(),
        "smoke_mv": smoke_mv,
        "smoke_alarm": smoke_alarm,
        "sampling_mode": "normal",
    }


def build_tracking_payload(
    camera_id: str,
    frame_width: int = 1280,
    frame_height: int = 720,
    ts_ms: int | None = None,
) -> dict:
    """实时跟踪报文：bbox 是归一化的 [x, y, w, h]，第一版 cat_id/identity 固定为空/不确定。"""
    return {
        "camera_id": camera_id,
        "ts_ms": ts_ms if ts_ms is not None else _now_ms(),
        "frame_width": frame_width,
        "frame_height": frame_height,
        "detections": [
            {"track_id": 1, "bbox": [0.18, 0.28, 0.22, 0.30], "confidence": 0.88},
            {"track_id": 2, "bbox": [0.62, 0.40, 0.20, 0.26], "confidence": 0.79},
        ],
    }


def scenario_steps(
    scenario: str,
    camera_id: str,
    cat_id: str | None,
    node_id: str,
    event_type: str,
    base_ts: int | None = None,
    step_ms: int = 1000,
) -> list[tuple[str, dict]]:
    """返回 [(消息类别, payload), ...]，按顺序发布。

    时间戳按 ``base_ts + n * step_ms`` 递推，保证后台按 ts 排序时顺序和语义一致
    （先进区、再基准称重、再下降、最后离开）。
    """
    base = base_ts if base_ts is not None else _now_ms()

    def ts(index: int) -> int:
        return base + index * step_ms

    steps: list[tuple[str, dict]] = []

    if scenario in {"feed", "drink"}:
        zone = "food" if scenario == "feed" else "water"
        base_food, base_water = 380.0, 1250.0
        drop = 18.0 if scenario == "feed" else 25.0
        steps.append(("zone", build_zone_payload(camera_id, zone, "enter", cat_id=cat_id, ts_ms=ts(0))))
        steps.append(("sensor", build_telemetry_payload(node_id, base_food, base_water, ts_ms=ts(1))))
        steps.append(
            (
                "sensor",
                build_telemetry_payload(
                    node_id,
                    base_food - drop if scenario == "feed" else base_food,
                    base_water - drop if scenario == "drink" else base_water,
                    ts_ms=ts(2),
                ),
            )
        )
        steps.append(("zone", build_zone_payload(camera_id, zone, "leave", cat_id=cat_id, ts_ms=ts(3))))
        return steps

    if scenario == "forbidden":
        return [
            ("zone", build_zone_payload(camera_id, "forbidden", "enter", cat_id=cat_id, ts_ms=ts(0))),
            ("zone", build_zone_payload(camera_id, "forbidden", "leave", cat_id=cat_id, ts_ms=ts(2))),
        ]

    if scenario == "multi-cat":
        # 两只猫同一时间进食物区、身份都不确定：后台应按 track_id 分别记两条 uncertain 活动
        return [
            (
                "zone",
                build_zone_payload(
                    camera_id, "food", "enter", track_id=1, cat_id=None, identity="uncertain", ts_ms=ts(0)
                ),
            ),
            (
                "zone",
                build_zone_payload(
                    camera_id, "food", "enter", track_id=2, cat_id=None, identity="uncertain", ts_ms=ts(0)
                ),
            ),
            (
                "zone",
                build_zone_payload(
                    camera_id, "food", "leave", track_id=1, cat_id=None, identity="uncertain", ts_ms=ts(2)
                ),
            ),
            (
                "zone",
                build_zone_payload(
                    camera_id, "food", "leave", track_id=2, cat_id=None, identity="uncertain", ts_ms=ts(2)
                ),
            ),
        ]

    if scenario == "anomaly":
        return [("event", build_event_payload(camera_id, event_type, "anomaly", cat_id=cat_id))]

    if scenario == "smoke":
        # 连发两帧：第二帧用来验证"同节点 60 秒去重"不会重复告警
        return [
            ("sensor", build_smoke_payload(node_id, ts_ms=ts(0))),
            ("sensor", build_smoke_payload(node_id, ts_ms=ts(1))),
        ]

    if scenario == "tracking":
        # 3 帧足够验证"只保留最新一帧"和 3 秒 stale 判定
        return [("tracking", build_tracking_payload(camera_id, ts_ms=ts(index))) for index in range(3)]

    raise ValueError(f"unknown scenario: {scenario}")


def run_scenario(
    scenario: str,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    camera_id: str = DEFAULT_CAMERA_ID,
    cat_id: str | None = None,
    node_id: str = DEFAULT_NODE_ID,
    event_type: str = "anomaly_cat_conflict",
    topic_prefix: str = DEFAULT_TOPIC_PREFIX,
    step_delay: float = 1.0,
) -> list[str]:
    """连上 Broker 并按顺序发布场景报文，返回发布过的主题列表。"""
    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"ai-sim-{uuid.uuid4().hex[:8]}")
    client.connect(host, port, keepalive=30)
    client.loop_start()
    published: list[str] = []
    step_ms = int(step_delay * 1000)
    try:
        for kind, payload in scenario_steps(
            scenario, camera_id, cat_id, node_id, event_type, base_ts=_now_ms(), step_ms=step_ms
        ):
            if kind == "sensor":
                topic = f"{topic_prefix}/sensor/{payload['node_id']}/telemetry"
            elif kind == "zone":
                topic = f"{topic_prefix}/ai/{camera_id}/zone"
            elif kind == "tracking":
                topic = f"{topic_prefix}/ai/{camera_id}/tracking"
            else:
                topic = f"{topic_prefix}/ai/{camera_id}/event"
            client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=1)
            published.append(topic)
            time.sleep(step_delay)
        time.sleep(0.5)
    finally:
        client.loop_stop()
        client.disconnect()
    return published


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PurrWatch 虚拟 AI 事件发生器")
    parser.add_argument(
        "--scenario",
        required=True,
        choices=["feed", "drink", "forbidden", "multi-cat", "anomaly", "smoke", "tracking"],
    )
    parser.add_argument("--host", default=os.environ.get("PURRWATCH_MQTT_HOST", DEFAULT_HOST))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PURRWATCH_MQTT_PORT", DEFAULT_PORT)))
    parser.add_argument("--camera-id", default=DEFAULT_CAMERA_ID)
    parser.add_argument(
        "--cat-id",
        default=None,
        help="兼容保留参数；第一版只识别猫，不区分个体身份，默认不填",
    )
    parser.add_argument("--node-id", default=DEFAULT_NODE_ID, help="重量变化用的传感器节点")
    parser.add_argument(
        "--event-type",
        default="anomaly_cat_conflict",
        help="anomaly 场景下的事件类型，如 anomaly_cat_conflict / zone_intrusion / prolonged_stay",
    )
    parser.add_argument("--topic-prefix", default=DEFAULT_TOPIC_PREFIX)
    parser.add_argument("--step-delay", type=float, default=1.0)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    steps = scenario_steps(args.scenario, args.camera_id, args.cat_id, args.node_id, args.event_type)
    if args.dry_run:
        for kind, payload in steps:
            print(kind, json.dumps(payload, ensure_ascii=False))
        return 0

    try:
        published = run_scenario(
            args.scenario,
            host=args.host,
            port=args.port,
            camera_id=args.camera_id,
            cat_id=args.cat_id,
            node_id=args.node_id,
            event_type=args.event_type,
            topic_prefix=args.topic_prefix,
            step_delay=args.step_delay,
        )
    except Exception as exc:  # noqa: BLE001 - CLI 场景下直接提示即可
        print(f"发布失败：{exc}", file=sys.stderr)
        return 1

    print(f"[ai-sim] scenario={args.scenario} camera={args.camera_id} 已发布 {len(published)} 条")
    for topic in published:
        print(f"  -> {topic}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
