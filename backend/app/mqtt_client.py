import json
import logging
import time

from .config import settings

logger = logging.getLogger(__name__)

_client = None


def publish_message(topic: str, payload: dict) -> bool:
    if _client is None:
        return False
    try:
        roi = topic.startswith("pet/ai/") and topic.endswith("/config/roi")
        info = _client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=1 if roi else 0, retain=roi)
        return info.rc == 0
    except Exception:
        return False


def _sensor_topic_node(topic: str, suffix: str) -> str | None:
    parts = topic.split("/")
    if len(parts) != 4 or parts[0] != "pet" or parts[1] != "sensor" or parts[3] != suffix:
        return None
    node_id = parts[2]
    return node_id if node_id else None


def _dispatch(topic: str, payload: dict) -> None:
    from .database import SessionLocal
    from .services import ingest

    with SessionLocal() as db:
        try:
            telemetry_node = _sensor_topic_node(topic, "telemetry")
            status_node = _sensor_topic_node(topic, "status")
            parts = topic.split("/")
            if parts[:2] == ["pet", "ai"] and len(parts) == 4:
                if payload.get("camera_id", parts[2]) != parts[2]:
                    return
                payload = {**payload, "camera_id": parts[2]}
            if telemetry_node is not None:
                ingest.ingest_telemetry(db, payload, expected_node_id=telemetry_node)
            elif status_node is not None:
                ingest.ingest_sensor_status(db, payload, expected_node_id=status_node)
            elif topic.startswith("pet/ai/") and topic.endswith("/event"):
                ingest.ingest_ai_event(db, payload)
            elif topic.startswith("pet/ai/") and topic.endswith("/zone"):
                ingest.ingest_ai_zone(db, payload)
            elif topic.startswith("pet/ai/") and topic.endswith("/tracking"):
                parts = topic.split("/")
                camera_from_topic = parts[2] if len(parts) >= 4 else None
                ingest.ingest_ai_tracking(db, payload, camera_id=camera_from_topic)
            elif topic.startswith("pet/device/") and topic.endswith("/state"):
                ingest.ingest_device_state(db, payload)
            elif topic.startswith("pet/device/") and topic.endswith("/ack"):
                ingest.ingest_device_ack(db, payload)
        except Exception:
            db.rollback()


def start_mqtt_client():
    global _client
    if not settings.mqtt_enabled:
        return None
    try:
        import paho.mqtt.client as mqtt
    except ImportError:
        return None
    try:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="purrwatch-backend")
        if settings.mqtt_username:
            client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

        def on_connect(client, userdata, flags, reason_code, properties=None):
            if getattr(reason_code, "is_failure", False):
                return
            client.subscribe("pet/#", qos=1)
            # Republish authoritative stored ROI after broker/backend restart.
            from .database import SessionLocal
            from .models import ROIConfig

            try:
                with SessionLocal() as db:
                    for row in db.query(ROIConfig).all():
                        client.publish(
                            f"pet/ai/{row.camera_id}/config/roi",
                            json.dumps(
                                {
                                    "camera_id": row.camera_id,
                                    "ts_ms": int(time.time() * 1000),
                                    "updated_ts_ms": row.updated_ts_ms,
                                    "zones": row.zones or {},
                                }
                            ),
                            qos=1,
                            retain=True,
                        )
            except Exception:
                logger.exception("ROI snapshot publishing failed")

        def on_message(client, userdata, message):
            try:
                payload = json.loads(message.payload.decode("utf-8"))
            except Exception:
                return
            _dispatch(message.topic, payload)

        client.on_connect = on_connect
        client.on_message = on_message
        client.connect_async(settings.mqtt_host, settings.mqtt_port, keepalive=30)
        client.loop_start()
        _client = client
        return client
    except Exception:
        _client = None
        return None


def stop_mqtt_client() -> None:
    global _client
    if _client is not None:
        try:
            _client.loop_stop()
            _client.disconnect()
        except Exception:
            pass
        _client = None
