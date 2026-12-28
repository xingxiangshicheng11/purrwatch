"""消息发布：MQTT（paho-mqtt v2）+ JSONL 落盘/标准输出。

- dry-run 或 mqtt.enabled=false 时不连接 Broker
- MQTT 断线由 paho 自动重连；未连接期间的消息暂存内存队列（上限 1000 条），连上后补发
- JSONL 每行格式与 demo.py 一致：{"topic": ..., "payload": {...}}
"""

from __future__ import annotations

import json
import logging
import threading
from collections import deque
from pathlib import Path
from typing import Any

from .config import CameraConfig
from .roi_sync import RoiMailbox

logger = logging.getLogger(__name__)


class JsonlRecorder:
    """把消息记录为 JSONL 文件；path=None 时写到标准输出。"""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._fh: Any = None
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = path.open("w", encoding="utf-8")

    def write(self, topic: str, payload: dict[str, Any]) -> None:
        line = json.dumps({"topic": topic, "payload": payload}, ensure_ascii=False)
        if self._fh is not None:
            self._fh.write(line + "\n")
            self._fh.flush()
        else:
            print(line, flush=True)

    def close(self) -> None:
        if self._fh is not None:
            try:
                self._fh.close()
            finally:
                self._fh = None


class Publisher:
    def __init__(
        self,
        cfg: CameraConfig,
        *,
        dry_run: bool = False,
        jsonl_path: Path | None = None,
        max_pending: int = 1000,
    ) -> None:
        self.cfg = cfg
        self.dry_run = bool(dry_run)
        self.zone_topic = f"pet/ai/{cfg.camera_id}/zone"
        self.event_topic = f"pet/ai/{cfg.camera_id}/event"
        self.tracking_topic = f"pet/ai/{cfg.camera_id}/tracking"
        self.roi_topic = f"pet/ai/{cfg.camera_id}/config/roi"
        self.roi = RoiMailbox(cfg.camera_id)
        self.published_count = 0

        self._pending: deque[tuple[str, dict[str, Any]]] = deque(maxlen=max_pending)
        self._pending_lock = threading.RLock()
        self._connected = False
        self._client: Any = None
        self._acks = deque(maxlen=max_pending)

        # 记录开关：显式给了 jsonl / dry-run / 未启用 MQTT 时至少有一个输出
        if jsonl_path is not None or self.dry_run or not cfg.mqtt.enabled:
            self._recorder: JsonlRecorder | None = JsonlRecorder(jsonl_path)
        else:
            self._recorder = None

        if not self.dry_run and cfg.mqtt.enabled:
            self._start_mqtt()

    # ------------------------------------------------------------------
    def _start_mqtt(self) -> None:
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            logger.warning("paho-mqtt 未安装，MQTT 不可用，降级为 JSONL 输出")
            if self._recorder is None:
                self._recorder = JsonlRecorder(None)
            return

        mq = self.cfg.mqtt
        try:
            client = mqtt.Client(
                mqtt.CallbackAPIVersion.VERSION2,
                client_id=mq.client_id,
                protocol=mqtt.MQTTv311,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("创建 MQTT 客户端失败，降级为 JSONL 输出: %s", exc)
            if self._recorder is None:
                self._recorder = JsonlRecorder(None)
            return

        if mq.username:
            client.username_pw_set(mq.username, mq.password or None)
        client.reconnect_delay_set(min_delay=1, max_delay=10)

        def on_connect(client, userdata, flags, reason_code, properties=None):  # noqa: ANN001
            if getattr(reason_code, "is_failure", False):
                logger.warning("MQTT 连接被拒绝: %s", reason_code)
                return
            client.subscribe(self.roi_topic, qos=1)
            with self._pending_lock:
                self._connected = True
                self._flush_pending(client)
            logger.info("MQTT 已连接 %s:%s (client_id=%s)", mq.host, mq.port, mq.client_id)

        def on_disconnect(client, userdata, disconnect_flags, reason_code, properties=None):  # noqa: ANN001
            was_connected = self._connected
            with self._pending_lock:
                self._connected = False
            if was_connected:
                logger.warning("MQTT 连接断开: %s，paho 将自动重连", reason_code)

        def on_message(client, userdata, message):
            if message.topic != self.roi_topic:
                return
            try:
                self.roi.offer(json.loads(message.payload))
            except (ValueError, TypeError, UnicodeError):
                logger.warning("Rejected invalid ROI configuration")

        client.on_message = on_message
        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        try:
            self._client = client
            client.connect_async(mq.host, mq.port, keepalive=mq.keepalive)
            client.loop_start()
        except Exception as exc:  # noqa: BLE001
            self._client = None
            logger.warning("MQTT 启动失败（%s），将仅输出 JSONL", exc)
            if self._recorder is None:
                self._recorder = JsonlRecorder(None)
            return
        self._client = client

    def _flush_pending(self, client: Any) -> None:
        while True:
            with self._pending_lock:
                if not self._pending:
                    return
                topic, payload = self._pending[0]
                if not self._publish_mqtt(client, topic, payload):
                    return
                self._pending.popleft()

    def _publish_mqtt(self, client: Any, topic: str, payload: dict[str, Any]) -> bool:
        data = json.dumps(payload, ensure_ascii=False)
        try:
            info = client.publish(topic, data, qos=0 if topic == self.tracking_topic else 1, retain=False)
            if topic != self.tracking_topic and info.rc in (0, 4):
                self._acks.append(info)
            if info.rc != 0:
                logger.warning("MQTT publish 返回错误 rc=%s topic=%s", info.rc, topic)
                return info.rc == 4 and topic != self.tracking_topic
            else:
                self.published_count += 1
                logger.debug("MQTT -> %s %s", topic, data)
                return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("MQTT publish 异常 topic=%s: %s", topic, exc)
            return False

    # ------------------------------------------------------------------
    def _emit(self, topic: str, payload: dict[str, Any]) -> None:
        if self._recorder is not None:
            self._recorder.write(topic, payload)
        if self._client is None:
            return
        with self._pending_lock:
            if topic == self.tracking_topic:
                if self._connected:
                    self._publish_mqtt(self._client, topic, payload)
                return
            if len(self._pending) == self._pending.maxlen:
                logger.warning("MQTT pending queue full; dropping oldest message")
            self._pending.append((topic, payload))
            if self._connected:
                self._flush_pending(self._client)

    def take_roi(self):
        return self.roi.take()

    def publish_tracking(self, payload: dict[str, Any]) -> None:
        self._emit(self.tracking_topic, payload)

    def publish_zone(self, payload: dict[str, Any]) -> None:
        self._emit(self.zone_topic, payload)

    def publish_event(self, payload: dict[str, Any]) -> None:
        self._emit(self.event_topic, payload)

    def publish_raw(self, topic: str, payload: dict[str, Any]) -> None:
        self._emit(topic, payload)

    def close(self) -> None:
        if self._client is not None:
            try:
                import time

                deadline = time.monotonic() + 2
                with self._pending_lock:
                    pending = list(self._acks)
                for info in pending:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    try:
                        info.wait_for_publish(timeout=remaining)
                    except (RuntimeError, ValueError):
                        pass
                self._client.disconnect()
                self._client.loop_stop()
            except Exception:  # noqa: BLE001
                pass
            finally:
                self._client = None
        if self._recorder is not None:
            self._recorder.close()
            self._recorder = None
