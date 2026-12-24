"""端到端链路测试：模拟器/虚拟设备 --MQTT--> 后台 --HTTP--> 校验。

这条链路只有真跑起来才算数，所以本文件的用例需要本机同时具备：

1. Mosquitto 在 ``127.0.0.1:1883`` 运行（匿名可连）；
2. 后台在 ``http://127.0.0.1:8000`` 运行，且启动时带 ``PURRWATCH_MQTT_ENABLED=true``。

启动后台的命令（PowerShell，在仓库根目录）：

    $env:PURRWATCH_MQTT_ENABLED="true"
    cd backend
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

条件不满足时整组用例 skip，不会让没起环境的机器跑失败。地址可用环境变量覆盖：
``PURRWATCH_API_BASE``、``PURRWATCH_MQTT_HOST``、``PURRWATCH_MQTT_PORT``。

覆盖场景：
- 传感器遥测经 MQTT 入库，字段与 docs/contracts/mqtt_topics.md 一致；
- 虚拟设备上线状态同步到 devices 表；
- 手动下发指令 → MQTT → 设备执行 → ack 回写 control_commands；
- 指令执行失败 → 生成"智能设备控制失败"告警；
- 设备从在线转离线 → 生成"智能设备离线"告警；
- AI 进食场景（zone + 称重下降）融合出 eating 事件并带片段路径；
- 进入禁区 → zone_intrusion 事件 + "进入禁区"告警；
- 多猫同框 → 两条 identity=uncertain 的活动记录；
- 异常事件上报 → 入库 + 对应告警。
"""

import os
import socket
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ai_event_sim
import sensor_sim
import virtual_devices as vdev

API_BASE = os.environ.get("PURRWATCH_API_BASE", "http://127.0.0.1:8000")
MQTT_HOST = os.environ.get("PURRWATCH_MQTT_HOST", "127.0.0.1")
MQTT_PORT = int(os.environ.get("PURRWATCH_MQTT_PORT", "1883"))
POLL_TIMEOUT_S = 10.0


def _tcp_reachable(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


def _backend_healthy() -> bool:
    try:
        response = httpx.get(f"{API_BASE}/health", timeout=2.0)
        return response.status_code == 200
    except httpx.HTTPError:
        return False


BROKER_UP = _tcp_reachable(MQTT_HOST, MQTT_PORT)
BACKEND_UP = _backend_healthy()

pytestmark = pytest.mark.skipif(
    not (BROKER_UP and BACKEND_UP),
    reason=f"需要 Mosquitto {MQTT_HOST}:{MQTT_PORT} 与后台 {API_BASE} 同时在线",
)


@pytest.fixture(scope="module")
def api() -> httpx.Client:
    with httpx.Client(base_url=API_BASE, timeout=5.0) as client:
        yield client


@pytest.fixture(autouse=True)
def baseline_alert_ids(api: httpx.Client):
    """记录用例开始前的告警 id，避免和历史数据混在一起断言。"""
    before = {item["id"] for item in api.get("/api/alerts").json()}
    yield before


def _wait_until(predicate, timeout: float = POLL_TIMEOUT_S, interval: float = 0.2, message: str = ""):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError(message or f"条件在 {timeout}s 内未满足，最后结果：{last}")


def _start_device_thread(args: list[str]) -> tuple[threading.Thread, list[int]]:
    """在后台线程里跑 virtual_devices.main()，返回线程和退出码容器。"""
    codes: list[int] = []

    def runner():
        codes.append(vdev.main(args))

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()
    return thread, codes


def _device_by_id(api: httpx.Client, device_id: str) -> dict:
    devices = api.get("/api/devices").json()
    for device in devices:
        if device["id"] == device_id:
            return device
    raise AssertionError(f"设备 {device_id} 不在 /api/devices 返回中")


def _new_alerts(api: httpx.Client, before: set[int]) -> list[dict]:
    return [item for item in api.get("/api/alerts").json() if item["id"] not in before]


def test_sensor_telemetry_is_persisted(api: httpx.Client):
    node_id = f"e2e-node-{uuid.uuid4().hex[:8]}"
    sensor_sim.run_mqtt(MQTT_HOST, MQTT_PORT, node_id, count=2, interval=0.2, run_seconds=5)

    reading = _wait_until(
        lambda: (
            api.get(f"/api/telemetry/latest?node_id={node_id}").json()
            if api.get(f"/api/telemetry/latest?node_id={node_id}").status_code == 200
            else None
        ),
        message=f"节点 {node_id} 的遥测没有入库",
    )

    # 字段必须和 docs/contracts/mqtt_topics.md 的 sensor telemetry 一致
    assert reading["node_id"] == node_id
    assert isinstance(reading["ts_ms"], int)
    assert reading["sampling_mode"] == "normal"
    assert reading["food_g"] > 0 and reading["water_g"] > 0
    assert 20 <= reading["temp_c"] <= 30
    assert 30 <= reading["humidity"] <= 80


def test_device_online_state_and_offline_alert(api: httpx.Client, baseline_alert_ids):
    # 种子里加湿器是 offline；让它上线一段时间再正常退出，覆盖"上线同步"和"离线告警"两件事
    thread, codes = _start_device_thread(
        ["--devices", "humidifier_living", "--run-seconds", "6", "--state-interval", "0"]
    )

    online = _wait_until(
        lambda: _device_by_id(api, "humidifier_living")["online"],
        message="虚拟设备上线后 devices.online 仍为 false",
    )
    assert online is True

    thread.join(timeout=15)
    assert codes == [0]

    offline = _wait_until(
        lambda: not _device_by_id(api, "humidifier_living")["online"],
        message="虚拟设备退出后 devices.online 没回到 false",
    )
    assert offline is True

    alerts = _wait_until(
        lambda: [a for a in _new_alerts(api, baseline_alert_ids) if a["title"] == "智能设备离线"],
        message="设备离线后没有生成告警",
    )
    assert all("humidifier_living" in alert["message"] for alert in alerts)


def test_manual_command_ack_roundtrip(api: httpx.Client):
    thread, codes = _start_device_thread(["--devices", "ac_living", "--run-seconds", "12", "--state-interval", "0"])
    try:
        _wait_until(lambda: _device_by_id(api, "ac_living")["online"], message="空调虚拟设备没上线")

        issued = api.post(
            "/api/devices/ac_living/commands",
            json={"command": "set_temperature", "params": {"target_temp_c": 25}},
        )
        assert issued.status_code == 201, issued.text
        command = issued.json()
        assert command["status"] == "pending"

        acked = _wait_until(
            lambda: next(
                (
                    item
                    for item in api.get("/api/devices/ac_living/commands?limit=20").json()
                    if item["command_id"] == command["command_id"] and item["status"] in {"success", "failed"}
                ),
                None,
            ),
            message="指令没有收到 ack 回写",
        )
        assert acked["status"] == "success", acked
        assert "25" in acked["message"]
        assert acked["acked_ts_ms"] is not None

        state = _device_by_id(api, "ac_living")["state"]
        assert state["target_temp_c"] == 25
    finally:
        thread.join(timeout=20)


def test_failed_command_creates_alert(api: httpx.Client, baseline_alert_ids):
    thread, codes = _start_device_thread(
        ["--devices", "fan_living", "--run-seconds", "12", "--state-interval", "0", "--fail-ack"]
    )
    try:
        _wait_until(lambda: _device_by_id(api, "fan_living")["online"], message="风扇虚拟设备没上线")

        issued = api.post("/api/devices/fan_living/commands", json={"command": "turn_on", "params": {}})
        assert issued.status_code == 201, issued.text
        command = issued.json()

        acked = _wait_until(
            lambda: next(
                (
                    item
                    for item in api.get("/api/devices/fan_living/commands?limit=20").json()
                    if item["command_id"] == command["command_id"] and item["status"] in {"success", "failed"}
                ),
                None,
            ),
            message="失败指令没有收到 ack",
        )
        assert acked["status"] == "failed", acked

        alerts = _wait_until(
            lambda: [a for a in _new_alerts(api, baseline_alert_ids) if a["title"] == "智能设备控制失败"],
            message="指令执行失败后没有生成告警",
        )
        assert any("fan_living" in alert["message"] for alert in alerts)
    finally:
        thread.join(timeout=20)


def _unique_camera(prefix: str = "e2e-cam") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def test_ai_feeding_event_fused_from_zone_and_weight(api: httpx.Client):
    camera_id = _unique_camera("e2e-feed")
    ai_event_sim.run_scenario("feed", host=MQTT_HOST, port=MQTT_PORT, camera_id=camera_id, step_delay=0.4)

    events = _wait_until(
        lambda: api.get(f"/api/events?camera_id={camera_id}").json(),
        message="AI 进食场景没有融合出事件",
    )
    event = events[0]
    assert event["category"] == "eating"
    assert event["event_type"] == "suspected_eating"
    assert event["cat_id"] is None
    assert event["identity"] == "uncertain"
    assert event["weight_change_g"] <= -3.0
    assert event["clip_path"], "进食事件应带片段路径，前端跳转回放要靠它"


def test_ai_forbidden_zone_creates_event_and_alert(api: httpx.Client, baseline_alert_ids):
    camera_id = _unique_camera("e2e-forbid")
    ai_event_sim.run_scenario("forbidden", host=MQTT_HOST, port=MQTT_PORT, camera_id=camera_id, step_delay=0.4)

    events = _wait_until(
        lambda: api.get(f"/api/events?camera_id={camera_id}").json(),
        message="进入禁区没有生成事件",
    )
    assert events[0]["event_type"] == "zone_intrusion"
    assert events[0]["category"] == "anomaly"

    alerts = _wait_until(
        lambda: [a for a in _new_alerts(api, baseline_alert_ids) if a["title"] == "进入禁区"],
        message="进入禁区没有生成告警",
    )
    assert any(camera_id in alert["message"] for alert in alerts)


def test_ai_multi_cat_records_are_uncertain(api: httpx.Client):
    camera_id = _unique_camera("e2e-multi")
    ai_event_sim.run_scenario("multi-cat", host=MQTT_HOST, port=MQTT_PORT, camera_id=camera_id, step_delay=0.4)

    records = _wait_until(
        lambda: api.get(f"/api/activity/records?camera_id={camera_id}").json(),
        message="多猫同框没有写入活动记录",
    )
    assert len(records) == 2, f"两只猫应各有一条记录，实际 {records}"
    assert {record["track_id"] for record in records} == {"1", "2"}
    assert all(record["identity"] == "uncertain" for record in records)
    assert all(record["cat_id"] is None for record in records)
    assert all(record["duration_s"] is not None for record in records)


def test_ai_anomaly_event_creates_alert(api: httpx.Client, baseline_alert_ids):
    camera_id = _unique_camera("e2e-anom")
    ai_event_sim.run_scenario(
        "anomaly",
        host=MQTT_HOST,
        port=MQTT_PORT,
        camera_id=camera_id,
        event_type="anomaly_cat_conflict",
        step_delay=0.4,
    )

    events = _wait_until(
        lambda: api.get(f"/api/events?camera_id={camera_id}").json(),
        message="异常事件没有入库",
    )
    assert events[0]["category"] == "anomaly"
    assert events[0]["event_type"] == "anomaly_cat_conflict"

    alerts = _wait_until(
        lambda: [a for a in _new_alerts(api, baseline_alert_ids) if a["title"] == "疑似猫冲突"],
        message="异常事件没有生成告警",
    )
    assert any(camera_id in alert["message"] for alert in alerts)
