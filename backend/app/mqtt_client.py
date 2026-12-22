from .config import settings

_client = None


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
