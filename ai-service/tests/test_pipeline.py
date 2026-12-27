import json
from types import SimpleNamespace

import numpy as np

import app.pipeline as pipeline
from app.config import parse_config

INSIDE_BBOX = (200.0, 200.0, 240.0, 320.0)  # bottom_center=(220/640, 320/360)=(0.344, 0.889) -> food
OUTSIDE_BBOX = (500.0, 200.0, 540.0, 320.0)  # bottom_center=(0.8125, 0.889) -> 不在任何区域


def make_cfg(min_dwell_s=1.0):
    raw = {
        "camera_id": "cam_bowls",
        "source": "assets/videos/fake.mp4",
        "source_type": "file",
        "zones": {
            "food": [[0.1, 0.5], [0.5, 0.5], [0.5, 0.95], [0.1, 0.95]],
        },
        "zone_rules": {"enter_confirm_s": 0.3, "leave_grace_s": 0.5, "track_lost_s": 3.0},
        "feeding": {"enabled": True, "zones": {"food": "suspected_eating"}, "min_dwell_s": min_dwell_s},
        "anomalies": {
            "cooldown_s": 60,
            "zone_intrusion": {"enabled": False, "zones": []},
            "prolonged_stay": {"enabled": False},
            "cat_conflict": {"enabled": False},
            "abnormal_activity": {"enabled": False},
        },
        "mqtt": {"enabled": False},
    }
    return parse_config(raw)


def make_frames(count, fps=3.0, base=1_000_000):
    for i in range(count):
        yield SimpleNamespace(
            frame=np.zeros((360, 640, 3), dtype=np.uint8),
            ts_ms=base + int(round(i * 1000 / fps)),
            frame_index=i,
            position_s=i / fps,
        )


class FakeSource:
    def __init__(self, *args, **kwargs):
        self._kwargs = kwargs

    def frames(self):
        return make_frames(15)


class FakeEosSource(FakeSource):
    def frames(self):
        return make_frames(12)


class ScriptedDetector:
    """0..inside_until 帧在 food 区域内，之后在区域外。"""

    inside_until = 8
    calls = 0

    def __init__(self, *args, **kwargs):
        ScriptedDetector.calls = 0

    def track(self, frame):
        i = ScriptedDetector.calls
        ScriptedDetector.calls += 1
        bbox = INSIDE_BBOX if i <= self.inside_until else OUTSIDE_BBOX
        return [SimpleNamespace(track_id=1, bbox=bbox, confidence=0.9)]


class AlwaysInsideDetector(ScriptedDetector):
    inside_until = 100


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_pipeline_emits_zone_and_feeding_event(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "VideoSource", FakeSource)
    monkeypatch.setattr(pipeline, "Detector", ScriptedDetector)
    out = tmp_path / "out.jsonl"
    stats = pipeline.run(make_cfg(), dry_run=True, jsonl_path=out)

    assert stats.frames == 15
    assert stats.zone_events == 2
    assert stats.events == 1
    assert stats.event_types == {"suspected_eating": 1}

    all_lines = read_jsonl(out)
    assert len([m for m in all_lines if m["topic"].endswith("/tracking")]) == stats.frames
    lines = [m for m in all_lines if not m["topic"].endswith("/tracking")]
    assert [m["topic"] for m in lines] == [
        "pet/ai/cam_bowls/zone",
        "pet/ai/cam_bowls/zone",
        "pet/ai/cam_bowls/event",
    ]
    enter, leave, event = [m["payload"] for m in lines]
    assert enter["state"] == "enter" and enter["zone"] == "food"
    assert enter["ts_ms"] == 1_000_333
    assert enter["track_id"] == 1
    assert enter["cat_id"] is None and enter["identity"] == "uncertain"

    assert leave["state"] == "leave" and leave["zone"] == "food"
    assert leave["ts_ms"] == 1_003_333

    assert event["event_type"] == "suspected_eating"
    assert event["category"] == "eating"
    assert event["ts_ms"] == 1_003_333
    assert event["start_ts_ms"] == 1_000_000
    assert event["end_ts_ms"] == 1_003_333
    assert event["weight_change_g"] is None
    assert event["cat_id"] is None and event["identity"] == "uncertain"
    assert event["meta"]["zone"] == "food"
    assert event["meta"]["closed_by"] == "normal"
    assert event["meta"]["duration_s"] == 3.33
    assert event["event_id"].startswith("evt-cam_bowls-1003333-")


def test_pipeline_flush_at_end_of_stream_keeps_feeding_event(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "VideoSource", FakeEosSource)
    monkeypatch.setattr(pipeline, "Detector", AlwaysInsideDetector)
    out = tmp_path / "eos.jsonl"
    stats = pipeline.run(make_cfg(), dry_run=True, jsonl_path=out)
    assert stats.events == 1
    all_lines = read_jsonl(out)
    assert len([m for m in all_lines if m["topic"].endswith("/tracking")]) == stats.frames
    lines = [m for m in all_lines if not m["topic"].endswith("/tracking")]
    topics = [m["topic"] for m in lines]
    assert topics == ["pet/ai/cam_bowls/zone", "pet/ai/cam_bowls/zone", "pet/ai/cam_bowls/event"]
    leave = lines[1]["payload"]
    event = lines[2]["payload"]
    assert leave["state"] == "leave" and leave["ts_ms"] == 1_003_667
    assert event["event_type"] == "suspected_eating"
    assert event["meta"]["closed_by"] == "eos"
    assert event["ts_ms"] == 1_003_667


def test_pipeline_short_stay_emits_no_feeding_event(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "VideoSource", FakeSource)
    monkeypatch.setattr(pipeline, "Detector", ScriptedDetector)
    out = tmp_path / "short.jsonl"
    stats = pipeline.run(make_cfg(min_dwell_s=10.0), dry_run=True, jsonl_path=out)
    assert stats.events == 0
    assert stats.zone_events == 2  # enter + leave 仍然上报，只是不生成进食候选事件
    assert all(m["topic"].endswith(("/zone", "/tracking")) for m in read_jsonl(out))


def test_pipeline_realtime_override_passed_to_source(monkeypatch, tmp_path):
    captured = {}

    class CapturingSource(FakeSource):
        def __init__(self, *args, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(pipeline, "VideoSource", CapturingSource)
    monkeypatch.setattr(pipeline, "Detector", ScriptedDetector)
    pipeline.run(make_cfg(), dry_run=True, jsonl_path=tmp_path / "x.jsonl", realtime=True)
    assert captured["realtime"] is True
    assert captured["infer_fps"] == 3.0
    pipeline.run(make_cfg(), dry_run=True, jsonl_path=tmp_path / "y.jsonl", realtime=False)
    assert captured["realtime"] is False
