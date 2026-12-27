import json

import pytest

from app.events import (
    EventIdGenerator,
    build_anomaly_payload,
    build_feeding_payload,
    build_zone_payload,
    feeding_confidence,
)
from app.identity import IdentityResult
from app.rules import RuleEvent
from app.zones import ZoneEvent

CONFIRMED_A = IdentityResult(cat_id="cat_a", identity="confirmed", confidence=0.9)
UNKNOWN = IdentityResult()


def zone_enter(shared=False):
    return ZoneEvent(
        zone="food",
        state="enter",
        track_id=7,
        ts_ms=1797840000000,
        confidence=0.86,
        enter_ts_ms=1797840000000,
        shared=shared,
    )


def zone_leave(dwell_s=120.0, shared=False):
    start = 1797839900000
    end = start + int(dwell_s * 1000)
    return ZoneEvent(
        zone="food",
        state="leave",
        track_id=7,
        ts_ms=end,
        confidence=0.84,
        enter_ts_ms=start,
        leave_ts_ms=end,
        dwell_s=dwell_s,
        mean_confidence=0.88,
        shared=shared,
        reason="normal",
    )


def test_event_id_generator_unique_and_formatted():
    gen = EventIdGenerator("cam_bowls")
    ids = [gen.next(1797840000000) for _ in range(3)] + [gen.next(1797840001000)]
    assert ids == [
        "evt-cam_bowls-1797840000000-001",
        "evt-cam_bowls-1797840000000-002",
        "evt-cam_bowls-1797840000000-003",
        "evt-cam_bowls-1797840001000-001",
    ]
    assert len(set(ids)) == 4


def test_zone_payload_contract_fields_and_default_unknown():
    payload = build_zone_payload("cam_bowls", zone_enter())
    assert set(payload) == {"camera_id", "ts_ms", "zone", "state", "track_id", "cat_id", "identity", "confidence"}
    assert payload == {
        "camera_id": "cam_bowls",
        "ts_ms": 1797840000000,
        "zone": "food",
        "state": "enter",
        "track_id": 7,
        "cat_id": "unknown",
        "identity": "uncertain",
        "confidence": 0.86,
    }


def test_zone_payload_confirmed_identity():
    payload = build_zone_payload("cam_bowls", zone_enter(), identity=CONFIRMED_A)
    assert payload["cat_id"] == "cat_a"
    assert payload["identity"] == "confirmed"


def test_zone_payload_shared_forces_uncertain_even_if_identified():
    payload = build_zone_payload("cam_bowls", zone_enter(shared=True), identity=CONFIRMED_A)
    assert payload["cat_id"] == "unknown"
    assert payload["identity"] == "uncertain"


def test_zone_payload_uncertain_identity_is_normalized():
    payload = build_zone_payload(
        "cam_bowls", zone_enter(), identity=IdentityResult(cat_id="cat_a", identity="uncertain", confidence=0.5)
    )
    assert payload["cat_id"] == "unknown"
    assert payload["identity"] == "uncertain"


def test_feeding_payload_contract_fields():
    gen = EventIdGenerator("cam_bowls")
    ev = build_feeding_payload(
        "cam_bowls",
        zone_leave(dwell_s=120.0),
        "suspected_eating",
        CONFIRMED_A,
        id_generator=gen,
        min_dwell_s=5.0,
        confidence_weight=0.5,
    )
    assert ev["event_id"] == "evt-cam_bowls-1797840020000-001"
    assert ev["camera_id"] == "cam_bowls"
    assert ev["ts_ms"] == 1797840020000
    assert ev["event_type"] == "suspected_eating"
    assert ev["category"] == "eating"
    assert ev["cat_id"] == "cat_a"
    assert ev["identity"] == "confirmed"
    assert ev["start_ts_ms"] == 1797839900000
    assert ev["end_ts_ms"] == 1797840020000
    assert ev["weight_change_g"] is None
    assert 0.0 <= ev["confidence"] <= 1.0
    assert ev["meta"]["zone"] == "food"
    assert ev["meta"]["duration_s"] == 120.0
    assert ev["meta"]["track_id"] == 7
    assert ev["meta"]["closed_by"] == "normal"
    json.dumps(ev, ensure_ascii=False)  # 可 JSON 序列化


def test_feeding_payload_drinking_and_shared_uncertain():
    gen = EventIdGenerator("cam_bowls")
    leave = ZoneEvent(
        zone="water",
        state="leave",
        track_id=3,
        ts_ms=2000,
        confidence=0.8,
        enter_ts_ms=1000,
        leave_ts_ms=2000,
        dwell_s=1.0,
        mean_confidence=0.8,
        shared=True,
    )
    ev = build_feeding_payload(
        "cam_bowls", leave, "suspected_drinking", CONFIRMED_A, id_generator=gen, min_dwell_s=5.0, confidence_weight=0.5
    )
    assert ev["category"] == "drinking"
    assert ev["cat_id"] == "unknown" and ev["identity"] == "uncertain"
    assert ev["start_ts_ms"] == 1000 and ev["end_ts_ms"] == 2000


def test_feeding_payload_rejects_non_leave():
    gen = EventIdGenerator("cam_bowls")
    with pytest.raises(ValueError):
        build_feeding_payload("cam_bowls", zone_enter(), "suspected_eating", CONFIRMED_A, id_generator=gen)
    with pytest.raises(ValueError):
        build_feeding_payload("cam_bowls", zone_leave(), "abnormal_activity", CONFIRMED_A, id_generator=gen)


def test_feeding_confidence_bounds():
    ev = zone_leave(dwell_s=120.0)
    assert 0.0 <= feeding_confidence(ev, 5.0, 0.5) <= 1.0
    short = ZoneEvent(
        zone="food", state="leave", track_id=1, ts_ms=1000, confidence=0.2, dwell_s=0.0, mean_confidence=0.2
    )
    assert feeding_confidence(short, 5.0, 1.0) == 0.2


def test_anomaly_payload_single_and_multi_track():
    gen = EventIdGenerator("cam_bowls")
    lookup = {7: CONFIRMED_A}.get
    single = RuleEvent(
        event_type="zone_intrusion",
        ts_ms=5000,
        start_ts_ms=4000,
        end_ts_ms=5000,
        confidence=0.9,
        track_ids=[7],
        meta={"zone": "forbidden", "duration_s": 1.0},
    )
    payload = build_anomaly_payload(
        "cam_bowls", single, identity_lookup=lambda tid: lookup(tid) or UNKNOWN, id_generator=gen
    )
    assert set(payload) == {
        "event_id",
        "camera_id",
        "ts_ms",
        "event_type",
        "category",
        "cat_id",
        "identity",
        "confidence",
        "start_ts_ms",
        "end_ts_ms",
        "weight_change_g",
        "meta",
    }
    assert payload["category"] == "anomaly"
    assert payload["cat_id"] == "cat_a" and payload["identity"] == "confirmed"
    assert payload["weight_change_g"] is None
    assert payload["meta"]["track_ids"] == [7]
    assert payload["meta"]["zone"] == "forbidden"

    multi = RuleEvent(
        event_type="cat_conflict",
        ts_ms=8000,
        start_ts_ms=6000,
        end_ts_ms=8000,
        confidence=0.85,
        track_ids=[1, 2],
        meta={"pairs": [{"a": 1, "b": 2, "dist_norm": 0.1}]},
    )
    payload2 = build_anomaly_payload("cam_bowls", multi, identity_lookup=lambda tid: CONFIRMED_A, id_generator=gen)
    assert payload2["cat_id"] == "unknown" and payload2["identity"] == "uncertain"
    assert payload2["meta"]["track_ids"] == [1, 2]
    assert payload2["event_id"] == "evt-cam_bowls-8000-001"

    with pytest.raises(ValueError):
        build_anomaly_payload(
            "cam_bowls",
            RuleEvent("suspected_eating", 0, 0, 0, 0.9, [1]),
            identity_lookup=lambda tid: UNKNOWN,
            id_generator=gen,
        )
