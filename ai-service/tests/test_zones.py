from app.zones import Observation, ZoneTracker, anchor_point, point_in_polygon

FRAME = (1000, 1000)
FOOD = [(0.1, 0.5), (0.4, 0.5), (0.4, 0.9), (0.1, 0.9)]


def ob(tid, inside, conf=0.9, x_offset=0):
    """inside=True 时锚点落在 food 内；否则落在画面右侧之外。"""
    if inside:
        return Observation(track_id=tid, bbox=(150 + x_offset, 600, 250 + x_offset, 800), confidence=conf)
    return Observation(track_id=tid, bbox=(600 + x_offset, 600, 700 + x_offset, 800), confidence=conf)


def make_tracker(**kwargs):
    params = dict(
        anchor="bottom_center", enter_confirm_s=0.6, leave_grace_s=1.2, track_lost_s=3.0, emit_leave_on_lost=True
    )
    params.update(kwargs)
    return ZoneTracker({"food": FOOD}, **params)


def test_point_in_polygon_basic():
    poly = [(0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8)]
    assert point_in_polygon((0.5, 0.5), poly) is True
    assert point_in_polygon((0.2, 0.5), poly) is True  # 边界算在内
    assert point_in_polygon((0.1, 0.5), poly) is False
    assert point_in_polygon((0.9, 0.9), poly) is False
    # 凹多边形：缺口处不应判为在内
    concave = [(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.5, 0.5), (0.1, 0.9)]
    assert point_in_polygon((0.5, 0.2), concave) is True
    assert point_in_polygon((0.5, 0.8), concave) is False


def test_anchor_point():
    assert anchor_point((100, 200, 300, 500), (1000, 1000), "bottom_center") == (0.2, 0.5)
    assert anchor_point((100, 200, 300, 500), (1000, 1000), "center") == (0.2, 0.35)


def test_enter_confirm_and_leave_grace():
    tracker = make_tracker()
    events = []
    # 0ms 进入，333ms 未达确认，667ms 确认 enter
    for i, ts in enumerate([0, 333, 667, 1000, 1333]):
        events += tracker.update(ts, [ob(1, True)], FRAME)
    enters = [e for e in events if e.state == "enter"]
    assert len(enters) == 1
    assert enters[0].ts_ms == 667
    assert enters[0].enter_ts_ms == 0
    assert enters[0].zone == "food"

    # 1666ms 起在区域外，宽限 1.2s：2667ms 才确认 leave
    for ts in [1666, 2000, 2333, 2667]:
        events += tracker.update(ts, [ob(1, False)], FRAME)
    leaves = [e for e in events if e.state == "leave"]
    assert len(leaves) == 1
    leave = leaves[0]
    assert leave.ts_ms == 2667
    assert leave.enter_ts_ms == 0
    assert leave.dwell_s == 2.667
    assert leave.reason == "normal"
    assert leave.mean_confidence == 0.9
    assert leave.shared is False


def test_short_presence_does_not_enter():
    tracker = make_tracker()
    events = tracker.update(0, [ob(1, True)], FRAME)
    events += tracker.update(333, [ob(1, True)], FRAME)
    events += tracker.update(667, [ob(1, False)], FRAME)
    events += tracker.update(1000, [ob(1, True)], FRAME)
    events += tracker.update(1333, [ob(1, True)], FRAME)
    # 第一次只停留 0.33s 未确认；1.0s 重新进入，到 1.333s 才 0.33s，仍未确认
    assert events == []
    events += tracker.update(1667, [ob(1, True)], FRAME)
    assert [e.state for e in events] == ["enter"]


def test_brief_detection_gap_within_grace_keeps_stay():
    tracker = make_tracker(enter_confirm_s=0.3)
    seen = []
    seen += tracker.update(0, [ob(1, True)], FRAME)
    seen += tracker.update(333, [ob(1, True)], FRAME)  # 333ms >= 300ms -> enter
    assert [e.state for e in seen] == ["enter"]
    # 下一帧检测短暂丢失（track 不在 obs 中），未超过宽限
    assert tracker.update(667, [], FRAME) == []
    assert tracker.update(1000, [ob(1, True)], FRAME) == []
    # 之后正常离开
    seen += tracker.update(1400, [ob(1, False)], FRAME)
    seen += tracker.update(2700, [ob(1, False)], FRAME)
    assert [e.state for e in seen] == ["enter", "leave"]
    assert seen[1].reason == "normal"


def test_track_lost_emits_leave_with_reason_lost():
    tracker = make_tracker()
    events = []
    for ts in [0, 333, 667]:
        events += tracker.update(ts, [ob(1, True)], FRAME)
    assert [e.state for e in events] == ["enter"]
    # track 彻底消失：宽限后补发 leave（lost）
    events = []
    for ts in [1000, 1333, 1667, 2000]:
        events += tracker.update(ts, [], FRAME)
    assert [e.state for e in events] == ["leave"]
    assert events[0].reason == "lost"
    assert tracker.update(5000, [], FRAME) == []  # 已清理，不重复


def test_shared_zone_marks_uncertain_candidate():
    tracker = make_tracker(enter_confirm_s=0.0, leave_grace_s=0.0)
    # 两只猫同时在食盆区
    events = tracker.update(0, [ob(1, True), ob(2, True, x_offset=20)], FRAME)
    enters = [e for e in events if e.state == "enter"]
    assert len(enters) == 2
    assert all(e.shared for e in enters)
    # track2 先离开，track1 仍共享过 -> leave 仍为 shared
    events = tracker.update(500, [ob(1, True)], FRAME)
    leaves = [e for e in events if e.state == "leave"]
    assert len(leaves) == 1 and leaves[0].track_id == 2 and leaves[0].shared is True
    events = tracker.update(1000, [ob(1, False)], FRAME)
    leaves = [e for e in events if e.state == "leave"]
    assert len(leaves) == 1 and leaves[0].track_id == 1 and leaves[0].shared is True


def test_single_track_not_shared():
    tracker = make_tracker(enter_confirm_s=0.0, leave_grace_s=0.0)
    events = tracker.update(0, [ob(1, True)], FRAME)
    assert events[0].state == "enter" and events[0].shared is False


def test_flush_closes_active_stays_with_eos():
    tracker = make_tracker()
    for ts in [0, 333, 667]:
        tracker.update(ts, [ob(1, True)], FRAME)
    events = tracker.flush(1000)
    assert len(events) == 1
    assert events[0].state == "leave"
    assert events[0].reason == "eos"
    assert events[0].dwell_s == 1.0
    assert tracker.flush(2000) == []
