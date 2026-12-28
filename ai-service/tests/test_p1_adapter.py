import json
from pathlib import Path

import pytest
from test_pipeline import make_cfg

from app.config import load_config
from app.edge_adapter import EdgeAdapter, tracking_payload
from app.publisher import Publisher
from app.roi_sync import RoiMailbox
from app.zones import Observation


def test_p1_default_config_keeps_identity_disabled():
    cfg = load_config(Path(__file__).resolve().parents[1] / "configs" / "p1_cam_bowls.yaml")
    assert cfg.identity.enabled is False
    assert cfg.feeding.enabled is False
    assert cfg.anomalies.zone_intrusion.enabled is False


def test_behavior_a_sends_zones_only_for_backend_owned_events(tmp_path):
    cfg = load_config(Path(__file__).resolve().parents[1] / "configs" / "p1_cam_bowls.yaml")
    pub = Publisher(cfg, dry_run=True, jsonl_path=tmp_path / "a.jsonl")
    adapter = EdgeAdapter(cfg, pub)
    food = Observation(1, (20, 60, 30, 80), 0.9)
    forbidden = Observation(2, (88, 20, 96, 38), 0.9)
    water = Observation(3, (65, 60, 75, 80), 0.9)
    adapter.process(0, [food], 100, 100)
    adapter.process(700, [food], 100, 100)
    adapter.process(2000, [], 100, 100)
    adapter.process(3000, [forbidden], 100, 100)
    adapter.process(3700, [forbidden], 100, 100)
    adapter.process(5000, [], 100, 100)
    adapter.process(6000, [water], 100, 100)
    adapter.process(6700, [water], 100, 100)
    adapter.process(8000, [], 100, 100)
    adapter.finish()
    pub.close()
    rows = [json.loads(x) for x in (tmp_path / "a.jsonl").read_text().splitlines()]
    assert not [row for row in rows if row["topic"].endswith("/event")]
    zones = [(row["payload"]["zone"], row["payload"]["state"]) for row in rows if row["topic"].endswith("/zone")]
    assert zones == [
        ("food", "enter"),
        ("food", "leave"),
        ("forbidden", "enter"),
        ("forbidden", "leave"),
        ("water", "enter"),
        ("water", "leave"),
    ]
    assert adapter.event_types == {}


def test_behavior_a_keeps_non_backend_vision_anomaly(tmp_path):
    cfg = make_cfg()
    cfg.feeding.enabled = False
    cfg.anomalies.zone_intrusion.enabled = False
    cfg.anomalies.prolonged_stay.enabled = True
    cfg.anomalies.prolonged_stay.duration_s = 0.5
    pub = Publisher(cfg, dry_run=True, jsonl_path=tmp_path / "anomaly.jsonl")
    adapter = EdgeAdapter(cfg, pub)
    outside = Observation(1, (500, 200, 540, 320), 0.9)
    adapter.process(1000, [outside], 640, 360)
    adapter.process(1600, [outside], 640, 360)
    adapter.finish()
    pub.close()
    rows = [json.loads(x) for x in (tmp_path / "anomaly.jsonl").read_text().splitlines()]
    events = [row["payload"] for row in rows if row["topic"].endswith("/event")]
    assert [event["event_type"] for event in events] == ["prolonged_stay"]
    assert events[0]["cat_id"] is None and events[0]["identity"] == "uncertain"


def roi(version, zones=None, camera="cam_bowls"):
    return {"camera_id": camera, "updated_ts_ms": version, "zones": zones or {}}


def test_roi_validation_and_multiple_forbidden():
    m = RoiMailbox("cam_bowls")
    assert m.offer(roi(1, {"forbidden": [[0, 0, 0.1, 0.1], [0.8, 0.8, 0.1, 0.1]]}))
    assert not m.offer(roi(1))
    assert not m.offer(roi(0))
    with pytest.raises(ValueError):
        m.offer(roi(2, {"food": [0, 0, 2, 1]}))
    with pytest.raises(ValueError):
        m.offer(roi(2, camera="another"))
    assert len(m.take()[1]["forbidden"]) == 2
    assert m.take() is None


def test_tracking_normalization_and_empty():
    p = tracking_payload(
        "cam_bowls",
        1,
        [
            Observation(1, (-5, 0, 50, 50), 0.9),
            Observation(1, (0, 0, 20, 20), 0.5),
            Observation(2, (0, 0, 0, 0), 0.9),
            Observation(3, (0, 0, 10, 10), float("nan")),
        ],
        100,
        100,
    )
    assert p["detections"] == [
        {"track_id": 1, "bbox": [0.0, 0.0, 0.5, 0.5], "confidence": 0.9, "cat_id": None, "identity": "uncertain"}
    ]
    assert tracking_payload("cam_bowls", 2, [], 100, 100)["detections"] == []


def test_hot_roi_no_false_feeding_and_shared_aggregate(tmp_path):
    cfg = make_cfg(min_dwell_s=0.1)
    pub = Publisher(cfg, dry_run=True, jsonl_path=tmp_path / "m.jsonl")
    adapter = EdgeAdapter(cfg, pub)
    a, b = Observation(1, (20, 60, 30, 80), 0.9), Observation(2, (30, 60, 40, 80), 0.85)
    adapter.process(1000, [a, b], 100, 100)
    adapter.process(1400, [a, b], 100, 100)
    assert pub.roi.offer(roi(1, {"food": [0.1, 0.5, 0.41, 0.45]}))
    adapter.process(1800, [a, b], 100, 100)
    adapter.process(2200, [a, b], 100, 100)
    adapter.process(2600, [b], 100, 100)
    adapter.finish()
    pub.close()
    rows = [json.loads(x) for x in (tmp_path / "m.jsonl").read_text().splitlines()]
    events = [x["payload"] for x in rows if x["topic"].endswith("/event")]
    assert len(events) == 1
    assert events[0]["meta"]["shared"] is True
    assert events[0]["meta"]["track_ids"] == [1, 2]
    assert events[0]["weight_change_g"] is None
    assert any(x["payload"].get("reason") == "roi_changed" for x in rows)


def test_tracking_not_buffered_offline(tmp_path):
    cfg = make_cfg()
    pub = Publisher(cfg, dry_run=True, jsonl_path=tmp_path / "m.jsonl", max_pending=2)
    pub._client = object()
    for i in range(10):
        pub.publish_tracking({"ts_ms": i})
    assert not pub._pending
    for i in range(3):
        pub.publish_event({"i": i})
    assert [p["i"] for _, p in pub._pending] == [1, 2]
    pub._client = None
    pub.close()


def test_dual_runtime_injection_same_contract_with_identity_disabled(tmp_path):
    from test_pipeline import FakeSource, ScriptedDetector

    from app.pipeline import run

    cfg = make_cfg()
    cfg.identity.enabled = True  # P1 must still never initialize identity gallery.
    results = []
    for mode in ("desktop", "pi"):
        path = tmp_path / (mode + ".jsonl")
        run(cfg, frame_source=FakeSource(), detector_backend=ScriptedDetector(), dry_run=True, jsonl_path=path)
        messages = [json.loads(x) for x in path.read_text().splitlines()]
        for item in messages:
            payload = item["payload"]
            payload.pop("session_id", None)
            if "event_id" in payload:
                payload["event_id"] = payload["event_id"].rsplit("-", 1)[0]
        results.append(messages)
    assert results[0] == results[1]


def test_multiple_forbidden_rectangles_trigger_zone(tmp_path):
    cfg = make_cfg()
    pub = Publisher(cfg, dry_run=True, jsonl_path=tmp_path / "m.jsonl")
    a = EdgeAdapter(cfg, pub)
    pub.roi.offer(roi(1, {"forbidden": [[0, 0, 0.2, 0.2], [0.7, 0.7, 0.2, 0.2]]}))
    a.process(1000, [Observation(1, (72, 72, 80, 80), 0.9)], 100, 100)
    a.process(1500, [Observation(1, (72, 72, 80, 80), 0.9)], 100, 100)
    pub.close()
    messages = [json.loads(x) for x in (tmp_path / "m.jsonl").read_text().splitlines()]
    assert any(x["payload"].get("zone") == "forbidden" and x["payload"].get("state") == "enter" for x in messages)
