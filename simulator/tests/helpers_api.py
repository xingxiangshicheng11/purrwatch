"""后台测试公共件：登录取 token、注册传感器节点与摄像头。

后台改成多用户后，`/api/*` 除 `/health`、`/api/auth/*`、`/docs` 外全部要 `Authorization: Bearer`，
另外 `ingest` 只接**已注册且已绑定 owner** 的 node_id/camera_id（未注册的消息被静默丢弃）。
所以 E2E 用例开工前必须先做这三件事，本模块把它们封装成幂等函数。

账号取环境变量 ``PURRWATCH_TEST_USERNAME`` / ``PURRWATCH_TEST_PASSWORD``，
默认是种子里的演示账号 ``demo / demo123456``（设备、摄像头、事件等演示数据都挂在它名下）。
"""

import os

import httpx

API_BASE = os.environ.get("PURRWATCH_API_BASE", "http://127.0.0.1:8000")
TEST_USERNAME = os.environ.get("PURRWATCH_TEST_USERNAME", "demo")
TEST_PASSWORD = os.environ.get("PURRWATCH_TEST_PASSWORD", "demo123456")


def login_client(timeout: float = 5.0) -> httpx.Client:
    """登录演示账号，返回已带 Authorization 头的客户端。"""
    client = httpx.Client(base_url=API_BASE, timeout=timeout)
    response = client.post("/api/auth/login", json={"username": TEST_USERNAME, "password": TEST_PASSWORD})
    if response.status_code != 200:
        client.close()
        raise RuntimeError(f"登录失败（{response.status_code}）：{response.text}")
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
    return client


def ensure_sensor_node(client: httpx.Client, node_id: str, name: str | None = None) -> str:
    """确保传感器节点存在；已存在（409）当成功，返回 node_id。"""
    response = client.post("/api/sensor-nodes", json={"node_id": node_id, "name": name or node_id})
    if response.status_code not in (201, 409):
        raise RuntimeError(f"注册节点 {node_id} 失败（{response.status_code}）：{response.text}")
    return node_id


def ensure_camera(client: httpx.Client, camera_id: str, name: str | None = None) -> str:
    """确保摄像头存在；已存在（409）当成功，返回 camera_id。"""
    response = client.post("/api/cameras", json={"id": camera_id, "name": name or camera_id})
    if response.status_code not in (201, 409):
        raise RuntimeError(f"注册摄像头 {camera_id} 失败（{response.status_code}）：{response.text}")
    return camera_id


def publish(host: str, port: int, topic: str, payload: dict, qos: int = 1) -> None:
    """连一次 Broker 发一条报文就断开（用于幂等、跟踪这类要精确控制 ts 的用例）。"""
    import json

    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"e2e-pub-{os.urandom(4).hex()}")
    client.connect(host, port, keepalive=30)
    client.loop_start()
    try:
        info = client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=qos)
        info.wait_for_publish(timeout=5.0)
    finally:
        client.loop_stop()
        client.disconnect()
