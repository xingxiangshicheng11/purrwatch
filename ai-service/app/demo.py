import argparse
import json
import time


def build_demo_messages(camera_id: str) -> list[dict]:
    now = int(time.time() * 1000)
    return [
        {
            "topic": f"pet/ai/{camera_id}/zone",
            "payload": {
                "camera_id": camera_id,
                "ts_ms": now - 120000,
                "zone": "food",
                "state": "enter",
                "track_id": 12,
                "cat_id": "cat_a",
                "identity": "confirmed",
                "confidence": 0.86,
            },
        },
        {
            "topic": f"pet/ai/{camera_id}/zone",
            "payload": {
                "camera_id": camera_id,
                "ts_ms": now,
                "zone": "food",
                "state": "leave",
                "track_id": 12,
                "cat_id": "cat_a",
                "identity": "confirmed",
                "confidence": 0.84,
            },
        },
        {
            "topic": f"pet/ai/{camera_id}/event",
            "payload": {
                "event_id": f"evt-demo-{int(time.time())}",
                "camera_id": camera_id,
                "ts_ms": now,
                "event_type": "suspected_eating",
                "category": "eating",
                "cat_id": "cat_a",
                "identity": "confirmed",
                "confidence": 0.82,
                "start_ts_ms": now - 120000,
                "end_ts_ms": now,
                "weight_change_g": -18.0,
                "meta": {"zone": "food", "duration_s": 120},
            },
        },
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="PurrWatch AI service demo events")
    parser.add_argument("--camera", default="cam_bowls")
    parser.add_argument("--jsonl", action="store_true")
    args = parser.parse_args()

    for message in build_demo_messages(args.camera):
        if args.jsonl:
            print(json.dumps(message, ensure_ascii=False))
        else:
            print(json.dumps(message, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
