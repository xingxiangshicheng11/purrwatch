"""media_pipeline.py 的纯逻辑单测：不调 ffmpeg，只测时间解析、分组、清理筛选。

跑法（仓库根目录）：

    python -m pytest scripts\\tests -q --no-header -p no:cacheprovider
"""

import os
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import media_pipeline as mp  # noqa: E402


def test_parse_segment_start_ok():
    stamp = mp.parse_segment_start("cam_bowls_20261224_123154.mp4")
    assert stamp is not None
    expected = int(datetime(2026, 12, 24, 12, 31, 54).timestamp() * 1000)
    assert stamp == expected


def test_parse_segment_start_with_collision_suffix():
    # 同一秒里第二次录制会加 _817 后缀，时间戳仍要能解出来
    assert mp.parse_segment_start("cam_bowls_20261224_123416_817.mp4") == mp.parse_segment_start(
        "cam_bowls_20261224_123416.mp4"
    )


@pytest.mark.parametrize("name", ["random.mp4", "cam_1_2_3.mp4", "noext"])
def test_parse_segment_start_bad(name):
    assert mp.parse_segment_start(name) is None


def test_segment_name_and_day_dir_roundtrip():
    when = datetime(2026, 12, 24, 12, 31, 54)
    name = mp.segment_name("cam_bowls", when)
    assert name == "cam_bowls_20261224_123154.mp4"
    ts = int(when.timestamp() * 1000)
    assert mp.day_dir(Path("storage"), "cam_bowls", ts) == Path("storage/recordings/cam_bowls/2026-12-24")
    assert mp.parse_segment_start(name) == ts


def test_clip_path():
    assert mp.clip_path(Path("storage"), "evt-abc") == Path("storage/clips/evt-abc.mp4")


def test_read_segment_list(tmp_path):
    csv = tmp_path / "list.csv"
    csv.write_text("seg_000.mp4,0.000000,30.080000\nseg_001.mp4,30.080000,60.080000\ngarbage\n", encoding="utf-8")
    rows = mp.read_segment_list(csv)
    assert [row["name"] for row in rows] == ["seg_000.mp4", "seg_001.mp4"]
    assert rows[1]["start_s"] == pytest.approx(30.08)


def test_read_segment_list_missing(tmp_path):
    assert mp.read_segment_list(tmp_path / "nope.csv") == []


def test_sidecar_assigns_run_ids(tmp_path):
    sidecar = tmp_path / "segments.csv"
    sidecar.write_text(
        "#run,1000,30\na_1.mp4,1000,31000\na_2.mp4,31000,61000\n#run,61500,30\nb_1.mp4,61500,91500\n",
        encoding="utf-8",
    )
    mapping = mp.read_segments_sidecar(tmp_path)
    assert mapping["a_1.mp4"]["run"] == f"{tmp_path.name}#1"
    assert mapping["a_2.mp4"]["run"] == mapping["a_1.mp4"]["run"]
    assert mapping["b_1.mp4"]["run"] == f"{tmp_path.name}#2"


def _seg(start, end, run=None, name=None):
    return {"path": Path(name or f"seg_{start}.mp4"), "start_ts_ms": start, "end_ts_ms": end, "run": run}


def test_group_runs_uses_run_marker_even_when_interleaved():
    # 两次录制时间上穿插，run 标记必须把它们分开
    segments = [
        _seg(1000, 4000, run="d#1"),
        _seg(3500, 6500, run="d#2"),
        _seg(4000, 7000, run="d#1"),
    ]
    runs = mp.group_runs(segments)
    assert len(runs) == 2
    assert {item["run"] for item in runs[0]} == {"d#1"}


def test_group_runs_fallback_contiguity_without_marker():
    segments = [_seg(1000, 31000), _seg(31000, 61000), _seg(71000, 101000)]
    runs = mp.group_runs(segments)
    assert len(runs) == 2
    assert len(runs[0]) == 2


def test_pick_run_prefers_best_coverage():
    run_a = [_seg(1000, 4000)]
    run_b = [_seg(3500, 6500), _seg(6500, 9500)]
    chosen, covered = mp.pick_run([run_a, run_b], 3600, 9000)
    assert chosen is run_b
    assert covered == 9000 - 3600


def test_pick_segment_hits_inside_window():
    segments = [_seg(1000, 4000), _seg(4000, 7000)]
    assert mp.pick_segment(segments, 4000)["start_ts_ms"] == 4000  # 边界归后一段
    assert mp.pick_segment(segments, 999) is None


def test_expired_recordings_only_recordings_tree(tmp_path):
    old = tmp_path / "recordings" / "cam" / "2026-01-01" / "cam_20260101_000000.mp4"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"x")
    fresh = tmp_path / "recordings" / "cam" / "2026-12-24" / "cam_20261224_000000.mp4"
    fresh.parent.mkdir(parents=True)
    fresh.write_bytes(b"x")
    clip = tmp_path / "clips" / "evt-1.mp4"
    clip.parent.mkdir(parents=True)
    clip.write_bytes(b"x")

    now = time.time()
    os.utime(old, (now - 10 * 86400, now - 10 * 86400))
    os.utime(clip, (now - 10 * 86400, now - 10 * 86400))

    expired = mp.expired_recordings(tmp_path, int(now * 1000), 7)
    assert expired == [old]


def test_collect_segments_reads_sidecar(tmp_path):
    day = tmp_path / "recordings" / "cam" / "2026-12-24"
    day.mkdir(parents=True)
    (day / "cam_20261224_100000.mp4").write_bytes(b"x")
    (day / "segments.csv").write_text("#run,1000,30\ncam_20261224_100000.mp4,1000,31000\n", encoding="utf-8")
    segments = mp.collect_segments(tmp_path, "cam")
    assert segments[0]["start_ts_ms"] == 1000
    assert segments[0]["end_ts_ms"] == 31000
    assert segments[0]["run"] == "2026-12-24#1"


def test_find_gaps_reports_gap_between_segments(tmp_path):
    first = tmp_path / "cam_20261224_100000.mp4"
    second = tmp_path / "cam_20261224_100100.mp4"
    segments = [
        {"path": first, "start_ts_ms": 0, "end_ts_ms": 10_000},
        {"path": second, "start_ts_ms": 12_000, "end_ts_ms": 22_000},
    ]
    gaps = mp.find_gaps(segments, gap_ms=1500)
    assert len(gaps) == 1
    assert gaps[0]["gap_ms"] == 2000
    assert gaps[0]["prev"] == first.name


def test_find_gaps_ignores_unknown_end(tmp_path):
    segments = [
        {"path": tmp_path / "a.mp4", "start_ts_ms": 0, "end_ts_ms": None},
        {"path": tmp_path / "b.mp4", "start_ts_ms": 99_000, "end_ts_ms": 100_000},
    ]
    assert mp.find_gaps(segments, gap_ms=1500) == []


def test_storage_usage_counts_only_video(tmp_path):
    day = tmp_path / "recordings" / "cam" / "2026-12-24"
    day.mkdir(parents=True)
    (day / "a.mp4").write_bytes(b"x" * 1024 * 1024)
    (day / "segments.csv").write_text("#run,0,30\n", encoding="utf-8")
    clips = tmp_path / "clips"
    clips.mkdir(parents=True)
    (clips / "evt.mp4").write_bytes(b"x" * 512 * 1024)
    usage = mp.storage_usage(tmp_path)
    assert usage["recordings_files"] == 1
    assert usage["recordings_mb"] == 1.0
    assert usage["clips_files"] == 1
    assert usage["clips_mb"] == 0.5


def test_incremental_segment_move_splits_day_and_sidecar(tmp_path):
    base_ms = int(datetime(2026, 12, 24, 23, 59, 58).timestamp() * 1000)
    run_dir = mp.day_dir(tmp_path, "cam", base_ms)
    run_dir.mkdir(parents=True)
    done: list[dict] = []
    seen: set[Path] = set()
    for idx, (start_s, end_s) in enumerate([(0.0, 4.0), (4.0, 8.0)]):
        name = f".tmp_seg_{base_ms}_{idx:03d}.mp4"
        (run_dir / name).write_bytes(b"x" * 4096)
        out = mp._move_recorded_segment(
            tmp_path,
            "cam",
            base_ms,
            4,
            {"name": name, "start_s": start_s, "end_s": end_s},
            run_dir,
            seen,
        )
        assert out is not None
        done.append(out)
    # 第一条从 12-24 23:59:58 开始 → 12-24；第二条从 12-25 00:00:02 开始 → 12-25
    assert done[0]["file_path"].startswith("storage/recordings/cam/2026-12-24/")
    assert done[1]["file_path"].startswith("storage/recordings/cam/2026-12-25/")
    day24_sidecar = tmp_path / "recordings" / "cam" / "2026-12-24" / "segments.csv"
    day25_sidecar = tmp_path / "recordings" / "cam" / "2026-12-25" / "segments.csv"
    assert day24_sidecar.is_file() and day25_sidecar.is_file()
    lines24 = day24_sidecar.read_text(encoding="utf-8").splitlines()
    lines25 = day25_sidecar.read_text(encoding="utf-8").splitlines()
    assert lines24[0].startswith("#run,") and len(lines24) == 2
    assert lines25[0].startswith("#run,") and len(lines25) == 2
    assert not any(p.name.startswith(f".tmp_seg_{base_ms}_") for p in run_dir.iterdir())
