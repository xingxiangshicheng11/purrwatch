import argparse
import json
import time


def build_payload(
    node_id: str, food_g: float, water_g: float, temp_c: float, humidity: float, sampling_mode: str
) -> dict:
    return {
        "node_id": node_id,
        "ts_ms": int(time.time() * 1000),
        "food_g": round(food_g, 1),
        "water_g": round(water_g, 1),
        "temp_c": round(temp_c, 1),
        "humidity": round(humidity, 1),
        "sampling_mode": sampling_mode,
    }


def run_dry(node_id: str, count: int, interval: float) -> None:
    food = 380.0
    water = 1250.0
    temp = 24.5
    humidity = 52.0
    for i in range(count):
        payload = build_payload(node_id, food, water, temp, humidity, "normal")
        print(json.dumps(payload, ensure_ascii=False))
        food = max(0.0, food - 1.5)
        water = max(0.0, water - 2.0)
        temp = round(temp + 0.1, 1)
        humidity = round(humidity + 0.2, 1)
        if i < count - 1 and interval > 0:
            time.sleep(interval)


def run_mqtt(host: str, port: int, node_id: str, count: int, interval: float, topic_prefix: str) -> None:
    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sim-{node_id}")
    client.connect(host, port, keepalive=30)
    client.loop_start()
    try:
        food = 380.0
        water = 1250.0
        temp = 24.5
        humidity = 52.0
        topic = f"{topic_prefix}/sensor/{node_id}/telemetry"
        for _ in range(count):
            payload = build_payload(node_id, food, water, temp, humidity, "normal")
            client.publish(topic, json.dumps(payload, ensure_ascii=False))
            food = max(0.0, food - 1.5)
            water = max(0.0, water - 2.0)
            if interval > 0:
                time.sleep(interval)
    finally:
        client.loop_stop()
        client.disconnect()


def main() -> None:
    parser = argparse.ArgumentParser(description="PurrWatch sensor telemetry simulator")
    parser.add_argument("--node-id", default="bowls-01")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--topic-prefix", default="pet")
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--count", type=int, default=0, help="0 means infinite")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    count = args.count if args.count > 0 else 1
    if args.dry_run:
        run_dry(args.node_id, count, args.interval)
    else:
        try:
            run_mqtt(
                args.host, args.port, args.node_id, count if args.count > 0 else 10**9, args.interval, args.topic_prefix
            )
        except Exception as exc:
            print(json.dumps({"error": str(exc), "hint": "start Mosquitto or use --dry-run"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
