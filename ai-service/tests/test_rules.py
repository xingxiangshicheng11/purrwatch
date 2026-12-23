from app.config import (
    AbnormalActivityConfig,
    AnomaliesConfig,
    CatConflictConfig,
    ProlongedStayConfig,
    ZoneIntrusionConfig,
)
from app.rules import AnomalyEngine
from app.zones import Observation, ZoneEvent

FRAME = (1000, 1000)


def obs(tid, cx, cy, size=80, conf=0.9):
    half = size / 2
    return Observation(track_id=tid, bbox=(cx - half, cy - half, cx + half, cy + half), confidence=conf)


def all_disabled(**overrides):
    cfg = AnomaliesConfig(
        cooldown_s=0.0,
        zone_intrusion=ZoneIntrusionConfig(enabled=False, zones=[], min_dwell_s=1.0),
        prolonged_stay=ProlongedStayConfig(enabled=False),
        cat_conflict=CatConflictConfig(enabled=False),
        abnormal_activity=AbnormalActivityConfig(enabled=False),
    )
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def test_prolonged_stay_emits_after_duration():
    cfg = all_disabled(prolonged_stay=ProlongedStayConfig(enabled=True, radius_norm=0.05, duration_s=3.0))
    engine = AnomalyEngine(cfg)
    events = []
    for ts in range(0, 3501, 500):
        events += engine.update(ts, [obs(1, 300, 300)], FRAME)
    assert len(events) == 1
    ev = events[0]
    assert ev.event_type == "prolonged_stay"
    assert ev.ts_ms == 3000
    assert ev.start_ts_ms == 0
    assert ev.track_ids == [1]
    assert ev.meta["duration_s"] == 3.0


def test_prolonged_stay_resets_when_cat_moves_away():
    cfg = all_disabled(prolonged_stay=ProlongedStayConfig(enabled=True, radius_norm=0.05, duration_s=2.0))
    engine = AnomalyEngine(cfg)
    events = []
    # 0~1000ms 在 A 点不动；1500ms 移动到 400px 外，之后在 B 点不动
    positions = [
        (0, 300, 300),
        (500, 300, 300),
        (1000, 300, 300),
        (1500, 700, 300),
        (2000, 700, 300),
        (2500, 700, 300),
        (3000, 700, 300),
        (3500, 700, 300),
        (4000, 700, 300),
    ]
    for ts, cx, cy in positions:
        events += engine.update(ts, [obs(1, cx, cy)], FRAME)
    assert len(events) == 1
    assert events[0].ts_ms == 3500
    assert events[0].start_ts_ms == 1500


def test_prolonged_stay_respects_cooldown():
    cfg = all_disabled(
        cooldown_s=10.0,
        prolonged_stay=ProlongedStayConfig(enabled=True, radius_norm=0.05, duration_s=1.0),
    )
    engine = AnomalyEngine(cfg)
    events = []
    for ts in range(0, 5001, 500):
        events += engine.update(ts, [obs(1, 300, 300)], FRAME)
    assert len(events) == 1
    assert events[0].ts_ms == 1000


def test_abnormal_activity_emits_on_sustained_speed():
    cfg = all_disabled(abnormal_activity=AbnormalActivityConfig(enabled=True, speed_norm=0.10, duration_s=1.0))
    engine = AnomalyEngine(cfg)
    events = []
    # 每 0.5s 移动 100px（画面宽 1000）=> 0.2 画面宽/秒
    for k, ts in enumerate(range(0, 3001, 500)):
        events += engine.update(ts, [obs(1, 100 + k * 100, 300)], FRAME)
    assert len(events) >= 1
    ev = events[0]
    assert ev.event_type == "abnormal_activity"
    assert ev.ts_ms == 1500
    assert ev.start_ts_ms == 500
    assert ev.track_ids == [1]
    assert ev.meta["threshold"] == 0.10
    assert ev.meta["speed_norm"] > 0.10


def test_abnormal_activity_not_triggered_when_stationary():
    cfg = all_disabled(abnormal_activity=AbnormalActivityConfig(enabled=True, speed_norm=0.10, duration_s=1.0))
    engine = AnomalyEngine(cfg)
    events = []
    for ts in range(0, 4001, 500):
        events += engine.update(ts, [obs(1, 300, 300)], FRAME)
    assert events == []


def test_abnormal_activity_ignores_reacquire_jump():
    cfg = all_disabled(abnormal_activity=AbnormalActivityConfig(enabled=True, speed_norm=0.10, duration_s=0.5))
    engine = AnomalyEngine(cfg)
    events = []
    events += engine.update(0, [obs(1, 100, 300)], FRAME)
    events += engine.update(500, [obs(1, 150, 300)], FRAME)
    # 中断 3 秒后在 800px 外重新出现，不应被当成超高速运动
    events += engine.update(3500, [obs(1, 900, 300)], FRAME)
    events += engine.update(4000, [obs(1, 910, 300)], FRAME)
    assert events == []


def test_cat_conflict_emits_when_close_and_moving():
    cfg = all_disabled(
        cat_conflict=CatConflictConfig(
            enabled=True, min_cats=2, max_centroid_dist_norm=0.18, min_speed_norm=0.08, duration_s=1.0
        )
    )
    engine = AnomalyEngine(cfg)
    events = []
    # 两只猫相距约 70px，同向每 0.5s 移动 100px
    for k, ts in enumerate(range(0, 3001, 500)):
        a = obs(1, 100 + k * 100, 300)
        b = obs(2, 150 + k * 100, 350)
        events += engine.update(ts, [a, b], FRAME)
    assert len(events) >= 1
    ev = events[0]
    assert ev.event_type == "cat_conflict"
    assert ev.ts_ms == 1500
    assert ev.start_ts_ms == 500
    assert ev.track_ids == [1, 2]
    assert ev.meta["pairs"][0]["dist_norm"] <= 0.18


def test_cat_conflict_not_triggered_when_far_apart():
    cfg = all_disabled(
        cat_conflict=CatConflictConfig(
            enabled=True, min_cats=2, max_centroid_dist_norm=0.18, min_speed_norm=0.08, duration_s=1.0
        )
    )
    engine = AnomalyEngine(cfg)
    events = []
    for k, ts in enumerate(range(0, 3001, 500)):
        a = obs(1, 100 + k * 100, 300)
        b = obs(2, 500 + k * 100, 800)  # 距离远大于阈值
        events += engine.update(ts, [a, b], FRAME)
    assert events == []


def _enter(zone="forbidden", tid=1, ts=0):
    return ZoneEvent(zone=zone, state="enter", track_id=tid, ts_ms=ts, confidence=0.9, enter_ts_ms=ts)


def _leave(zone="forbidden", tid=1, ts=0):
    return ZoneEvent(
        zone=zone,
        state="leave",
        track_id=tid,
        ts_ms=ts,
        confidence=0.9,
        enter_ts_ms=0,
        leave_ts_ms=ts,
        dwell_s=ts / 1000.0,
    )


def test_zone_intrusion_emits_while_staying_and_dedups():
    cfg = all_disabled(zone_intrusion=ZoneIntrusionConfig(enabled=True, zones=["forbidden"], min_dwell_s=1.0))
    engine = AnomalyEngine(cfg)
    events = []
    events += engine.update(0, [obs(1, 900, 300)], FRAME, [_enter(ts=0)])
    assert events == []
    events += engine.update(500, [obs(1, 900, 300)], FRAME)
    assert events == []
    events += engine.update(1000, [obs(1, 900, 300)], FRAME)
    assert [e.event_type for e in events] == ["zone_intrusion"]
    ev = events[0]
    assert ev.ts_ms == 1000 and ev.start_ts_ms == 0
    assert ev.meta["zone"] == "forbidden"
    assert ev.track_ids == [1]

    # 仍停留：不重复上报
    events = engine.update(1500, [obs(1, 900, 300)], FRAME)
    assert events == []

    # 离开后再次进入：重新上报
    events = engine.update(2000, [obs(1, 500, 300)], FRAME, [_leave(ts=2000)])
    assert events == []
    events = engine.update(2500, [obs(1, 900, 300)], FRAME, [_enter(ts=2500)])
    events += engine.update(3500, [obs(1, 900, 300)], FRAME)
    assert [e.event_type for e in events] == ["zone_intrusion"]
    assert events[0].ts_ms == 3500


def test_zone_intrusion_not_triggered_for_short_stay_or_cooldown():
    cfg = all_disabled(
        cooldown_s=60.0,
        zone_intrusion=ZoneIntrusionConfig(enabled=True, zones=["forbidden"], min_dwell_s=2.0),
    )
    engine = AnomalyEngine(cfg)
    # 只停留 1s 就离开：不触发
    events = engine.update(0, [obs(1, 900, 300)], FRAME, [_enter(ts=0)])
    events += engine.update(1000, [obs(1, 500, 300)], FRAME, [_leave(ts=1000)])
    assert events == []
    # 再进入并停留 2s：触发一次
    events = engine.update(2000, [obs(1, 900, 300)], FRAME, [_enter(ts=2000)])
    events += engine.update(4000, [obs(1, 900, 300)], FRAME)
    assert [e.event_type for e in events] == ["zone_intrusion"]
    # 冷却 60s 内另一只猫进入并停留：不重复
    events = engine.update(5000, [obs(2, 900, 400)], FRAME, [_enter(tid=2, ts=5000)])
    events += engine.update(7000, [obs(2, 900, 400)], FRAME)
    assert events == []
