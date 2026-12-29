"""断连重连测试：Broker 挂掉再起来，模拟器能不能自己接回去继续发。

不碰系统里那个常驻的 mosquitto 服务（停服务需要管理员权限，也不该动别人的环境），
而是自己起一个独立实例占一个冷门端口，测完杀掉。

依赖：``D:\\Mosquitto\\mosquitto.exe``（可用环境变量 ``PURRWATCH_MOSQUITTO_EXE`` 覆盖）。
找不到 exe 或端口被占时整组 skip。

实测流程（2026-12-24）：起 Broker → 模拟节点发遥测 → kill Broker → 等 4 秒 →
重新起 Broker → 节点自动重连，重启后仍继续收到遥测。
"""

import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import sensor_sim

BROKER_PORT = 18841
MOSQUITTO_EXE = (
    os.environ.get("PURRWATCH_MOSQUITTO_EXE")
    or shutil.which("mosquitto")
    or shutil.which("mosquitto.exe")
    or "mosquitto"
)


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _wait_port(port: int, timeout: float = 8.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


EXE_OK = Path(MOSQUITTO_EXE).exists()
PORT_OK = _port_free(BROKER_PORT)

pytestmark = pytest.mark.skipif(
    not (EXE_OK and PORT_OK),
    reason=f"需要 {MOSQUITTO_EXE} 且端口 {BROKER_PORT} 空闲",
)


def _start_broker() -> subprocess.Popen:
    process = subprocess.Popen(
        [MOSQUITTO_EXE, "-p", str(BROKER_PORT)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert _wait_port(BROKER_PORT), "Broker 启动后端口没监听"
    return process


class _Collector:
    def __init__(self) -> None:
        self.messages: list[tuple[float, str, str]] = []
        self._lock = threading.Lock()

    def on_message(self, client, userdata, message):
        with self._lock:
            self.messages.append((time.time(), message.topic, message.payload.decode("utf-8", "replace")))

    def since(self, ts: float, topic_suffix: str = "") -> list[tuple[float, str, str]]:
        with self._lock:
            return [item for item in self.messages if item[0] >= ts and topic_suffix in item[1]]


def test_simulator_reconnects_after_broker_restart():
    node_id = f"e2e-reconnect-{int(time.time())}"
    broker = _start_broker()
    collector = _Collector()

    sub = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="e2e-reconnect-sub")
    sub.on_message = collector.on_message

    def resubscribe(client, userdata, flags, reason_code, properties=None):
        if reason_code == 0:
            client.subscribe(f"pet/sensor/{node_id}/#", qos=1)

    # Broker 重启后订阅端也要自己接回来，否则看的是"订阅端没连上"而不是"模拟器没重连"
    sub.on_connect = resubscribe
    sub.reconnect_delay_set(min_delay=1, max_delay=3)
    sub.connect("127.0.0.1", BROKER_PORT, keepalive=15)
    sub.loop_start()

    errors: list[str] = []

    def run_node():
        try:
            sensor_sim.run_mqtt(
                "127.0.0.1",
                BROKER_PORT,
                node_id,
                count=0,
                interval=1.0,
                status_interval=2.0,
                keepalive=15,
                run_seconds=45,
            )
        except Exception as exc:  # noqa: BLE001 - 线程里把异常带回主线程断言
            errors.append(repr(exc))

    node_thread = threading.Thread(target=run_node, daemon=True)
    node_thread.start()

    try:
        first_batch = _wait_until_messages(collector, 0.0, "/telemetry", count=2, timeout=8)
        assert first_batch, "Broker 正常时就没收到遥测，后续重连测试没意义"

        broker.kill()
        broker.wait(timeout=5)
        assert not _wait_port(BROKER_PORT, timeout=2.0), "Broker 应该已经停掉了"

        time.sleep(4)

        restart_ts = time.time()
        broker = _start_broker()

        after = _wait_until_messages(collector, restart_ts, "/telemetry", count=2, timeout=20)
        assert after, f"Broker 重启后 {node_id} 没有恢复上报；重启后收到的报文：{collector.since(restart_ts)}"
        assert not errors, errors
    finally:
        broker.kill()
        broker.wait(timeout=5)
        sub.loop_stop()
        sub.disconnect()
        node_thread.join(timeout=10)


def _wait_until_messages(collector: _Collector, since: float, suffix: str, count: int, timeout: float):
    deadline = time.time() + timeout
    while time.time() < deadline:
        batch = collector.since(since, suffix)
        if len(batch) >= count:
            return batch
        time.sleep(0.2)
    return collector.since(since, suffix)
