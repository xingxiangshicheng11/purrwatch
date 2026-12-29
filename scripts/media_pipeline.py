"""录像分段、事件片段截取与录像清理（FFmpeg 驱动）。

严格遵守 ``docs/contracts/storage_layout.md`` 的目录约定：

    storage/recordings/{camera_id}/{YYYY-MM-DD}/{camera_id}_{YYYYMMDD_HHMMSS}.mp4
    storage/clips/{event_id}.mp4

子命令：

- ``testvideo``  造一段测试视频（没有摄像头时当输入源）
- ``record``     从文件或 RTSP 源分段录制（默认 60 秒一段）
- ``clip``       按事件起始时间从录像里截出片段，落到 clips/{event_id}.mp4
- ``cleanup``    删除超期录像（只动 recordings/，默认演练，加 --apply 才真删）
- ``list``       列出录像与片段，打印大小和时长

示例：

.. code-block:: powershell

    python scripts/media_pipeline.py testvideo --out storage/test/pattern.mp4 --duration 120
    python scripts/media_pipeline.py record --source storage/test/pattern.mp4 --camera-id cam_bowls --segment 30
    python scripts/media_pipeline.py list
    python scripts/media_pipeline.py clip --camera-id cam_bowls --event-id evt-demo --start-ts-ms 1798080000000 --duration 15
    python scripts/media_pipeline.py cleanup                    # 演练，天数读后台设置
    python scripts/media_pipeline.py cleanup --days 7 --apply    # 真删，手动指定 7 天

注意（如实说明）：

1. ``-c copy`` 按关键帧切，片段的起点可能比请求时间稍早（通常 < 2 秒），这是为了避免重编码掉画质；
2. ``record`` 只负责写文件；加 ``--register``（需 ``--token``）时按 ``--register-interval`` 把已完成分段增量 ``POST /api/recordings`` 登记；不加则仅落盘，由录制服务/后台登记。
3. ffmpeg/ffprobe 找不到时脚本会去 winget 安装目录兜底查找，也可以用 ``--ffmpeg`` / ``--ffprobe`` 显式指定（Windows 可设 ``FFPROBE_EXE``）；``--register``/``cleanup`` 需要 Python ``httpx``。
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STORAGE = REPO_ROOT / "storage"
DEFAULT_CAMERA = "cam_bowls"
DEFAULT_SEGMENT_S = 60
DEFAULT_DURATION_S = 15
DEFAULT_API_BASE = "http://127.0.0.1:8000"
DEFAULT_RETENTION_DAYS = 7
MS_PER_DAY = 24 * 3600 * 1000


# ------------------------------------------------------------------ 工具定位
def find_tool(name: str, override: str | None = None) -> str:
    """找 ffmpeg / ffprobe：先看 --ffmpeg、再看 PATH、最后看 winget 安装目录。"""
    if override:
        path = Path(override)
        if not path.exists():
            raise SystemExit(f"指定的 {name} 不存在：{override}")
        return str(path)
    found = shutil.which(name)
    if found:
        return found
    local_appdata = os.environ.get("LOCALAPPDATA", "")
    if local_appdata:
        packages = Path(local_appdata) / "Microsoft" / "WinGet" / "Packages"
        for candidate in sorted(packages.glob(f"Gyan.FFmpeg_*/ffmpeg-*/bin/{name}.exe")):
            if candidate.exists():
                return str(candidate)
    raise SystemExit(
        f"找不到 {name}。装一下：winget install --id Gyan.FFmpeg -e\n（装完后新开终端，或用 --ffmpeg 指定完整路径）"
    )


def _tool_override(args: argparse.Namespace) -> str | None:
    return getattr(args, "ffmpeg", None)


def _ffprobe_override(args: argparse.Namespace) -> str | None:
    return getattr(args, "ffprobe", None) or os.environ.get("FFPROBE_EXE")


def _ffprobe_for(ffmpeg_path: str, override: str | None) -> str:
    if override:
        path = Path(override)
        if not path.exists():
            raise SystemExit(f"指定的 ffprobe 不存在：{override}")
        return str(path)
    sibling = Path(ffmpeg_path).with_name("ffprobe.exe")
    return str(sibling) if sibling.exists() else find_tool("ffprobe")


def probe_duration_s(ffprobe: str, path: Path) -> float | None:
    command = [
        ffprobe,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "format=duration",
        "-of",
        "default=nk=1:nw=1",
        str(path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        return round(float(result.stdout.strip() or 0), 2) or None
    except (subprocess.SubprocessError, ValueError):
        return None


# ------------------------------------------------------------------ 纯逻辑（可单测）
def parse_segment_start(name: str) -> int | None:
    """从文件名解析录像段起始时间（epoch 毫秒，本地时区）。

    契约名是 ``cam_bowls_20261224_101500.mp4``，即 ``{camera_id}_{YYYYMMDD}_{HHMMSS}``；
    同一秒重复录制时脚本会补一个毫秒后缀（``..._101500_817.mp4``），这里只认那个 14 位数字串。
    """
    parts = Path(name).stem.split("_")
    for index in range(len(parts) - 1):
        date_part, time_part = parts[index], parts[index + 1]
        if len(date_part) != 8 or len(time_part) != 6:
            continue
        if not (date_part.isdigit() and time_part.isdigit()):
            continue
        try:
            stamp = datetime.strptime(f"{date_part}{time_part}", "%Y%m%d%H%M%S")
        except ValueError:
            return None
        if not 1970 <= stamp.year <= 2100:
            return None
        return int(stamp.timestamp() * 1000)
    return None


def segment_name(camera_id: str, when: datetime) -> str:
    return f"{camera_id}_{when.strftime('%Y%m%d_%H%M%S')}.mp4"


def day_dir(storage: Path, camera_id: str, ts_ms: int) -> Path:
    day = datetime.fromtimestamp(ts_ms / 1000).strftime("%Y-%m-%d")
    return storage / "recordings" / camera_id / day


def clip_path(storage: Path, event_id: str) -> Path:
    return storage / "clips" / f"{event_id}.mp4"


def read_segment_list(path: Path) -> list[dict]:
    """读 ffmpeg 的 ``-segment_list csv``：每行 ``文件名,起始秒,结束秒``（相对录制开始）。"""
    rows: list[dict] = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        cells = line.split(",")
        if len(cells) < 3:
            continue
        try:
            rows.append({"name": cells[0], "start_s": float(cells[1]), "end_s": float(cells[2])})
        except ValueError:
            continue
    return rows


def read_segments_sidecar(day_path: Path) -> dict[str, dict]:
    """读录制时写下的 ``segments.csv``，作为时间与"哪一次录制"的准绳。

    文件格式（每次录制以 ``#run,<起始毫秒>,<分段秒数>`` 开头，其后是该次录制的分段行）：

        #run,1798086684792,30
        cam_bowls_20261224_123124.mp4,1798086684792,1798086714872
        ...
    """
    sidecar = day_path / "segments.csv"
    mapping: dict[str, dict] = {}
    if not sidecar.exists():
        return mapping
    run_index = 0
    for line in sidecar.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#run"):
            run_index += 1
            continue
        cells = line.split(",")
        if len(cells) < 3:
            continue
        try:
            mapping[cells[0]] = {
                "start_ts_ms": int(cells[1]),
                "end_ts_ms": int(cells[2]),
                "run": f"{day_path.name}#{run_index}",
            }
        except ValueError:
            continue
    return mapping


def collect_segments(storage: Path, camera_id: str) -> list[dict]:
    """列出某摄像头的所有录像段，按起始时间排序。

    时间来源优先级：目录里的 ``segments.csv``（录制时实测，最准）> 文件名里的时间戳。
    ``end_ts_ms`` 若未知留 None，由调用方用 ffprobe 补。
    """
    segments: list[dict] = []
    root = storage / "recordings" / camera_id
    if not root.exists():
        return segments
    for path in sorted(root.rglob("*.mp4")):
        sidecar = read_segments_sidecar(path.parent)
        known = sidecar.get(path.name)
        if known:
            start_ms, end_ms, run = known["start_ts_ms"], known["end_ts_ms"], known["run"]
        else:
            start_ms, end_ms, run = parse_segment_start(path.name), None, None
        if start_ms is None:
            continue
        segments.append({"path": path, "start_ts_ms": start_ms, "end_ts_ms": end_ms, "run": run})
    segments.sort(key=lambda item: item["start_ts_ms"])
    return segments


def group_runs(segments: list[dict], tolerance_ms: int = 2000) -> list[list[dict]]:
    """把同一"次"录制产生的段归到一起。

    优先用 ``segments.csv`` 里的 run 标记（录制时写下的，最可靠）；老数据没有标记时退回
    按时间连续性判断（后段起点与上段终点相差在 ``tolerance_ms`` 内视为同一次录制）。
    不分组的话，同一天两次录制在时间上穿插，截片段会把两次的画面拼在一起。
    """
    if all(segment.get("run") for segment in segments):
        runs: dict[str, list[dict]] = {}
        for segment in segments:
            runs.setdefault(segment["run"], []).append(segment)
        return [sorted(run, key=lambda item: item["start_ts_ms"]) for run in runs.values()]

    grouped: list[list[dict]] = []
    for segment in segments:
        if grouped and abs(segment["start_ts_ms"] - grouped[-1][-1]["end_ts_ms"]) <= tolerance_ms:
            grouped[-1].append(segment)
        else:
            grouped.append([segment])
    return grouped


def pick_run(runs: list[list[dict]], start_ms: int, end_ms: int) -> tuple[list[dict], int]:
    """选覆盖 [start_ms, end_ms) 最多的那次录制，返回（该次录制的段, 覆盖毫秒）。"""
    best_run: list[dict] = []
    best_cover = 0
    for run in runs:
        cover = sum(max(0, min(end_ms, item["end_ts_ms"]) - max(start_ms, item["start_ts_ms"])) for item in run)
        if cover > best_cover:
            best_run, best_cover = run, cover
    return best_run, best_cover


def pick_segment(segments: list[dict], ts_ms: int) -> dict | None:
    """找出包含指定时间戳的录像段（依赖已填好的 end_ts_ms）。"""
    for segment in segments:
        end = segment.get("end_ts_ms")
        if end is not None and segment["start_ts_ms"] <= ts_ms < end:
            return segment
    return None


def expired_recordings(storage: Path, now_ms: int, days: int) -> list[Path]:
    """超期录像文件：只看 recordings/ 下的 mp4，按 mtime 判定，不动 clips/。"""
    cutoff = now_ms - max(1, int(days)) * MS_PER_DAY
    root = storage / "recordings"
    expired: list[Path] = []
    if not root.exists():
        return expired
    for path in sorted(root.rglob("*.mp4")):
        try:
            if int(path.stat().st_mtime * 1000) < cutoff:
                expired.append(path)
        except OSError:
            continue
    return expired


# ------------------------------------------------------------------ 子命令实现
def run_ffmpeg(ffmpeg: str, args: list[str], echo: bool = True) -> None:
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *args]
    if echo:
        print(" ".join(command), flush=True)
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"ffmpeg 失败（{result.returncode}）：\n{result.stderr.strip()}")


def cmd_testvideo(args: argparse.Namespace) -> int:
    ffmpeg = find_tool("ffmpeg", _tool_override(args))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(
        ffmpeg,
        [
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={args.size}:rate={args.fps}",
            "-t",
            str(args.duration),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "veryfast",
            str(out),
        ],
    )
    ffprobe = _ffprobe_for(ffmpeg, _ffprobe_override(args))
    print(f"[ok] 测试视频：{out}  时长 {probe_duration_s(ffprobe, out)}s")
    return 0


def register_segments(rows: list[dict], camera_id: str, api_base: str, token: str) -> int:
    """把录好的分段写进后台 recordings 表（POST /api/recordings）。

    后台没开、没 token、摄像头没登记时都只是告警：录像文件已经落盘，不能因为入库失败丢文件。
    后端要求 file_path 必须以 storage/recordings/ 开头，本函数直接透传 cmd_record 生成的路径。
    """
    if not token:
        print("[!] 没有 token（--token 或环境变量 PURRWATCH_TOKEN），跳过入库；录像文件已在盘上")
        return 0

    try:
        import httpx
    except ImportError:
        print(
            "[!] 缺少 Python 依赖 httpx：请运行 python -m pip install -r scripts/requirements.txt（或 backend/requirements.txt）"
        )
        return 0

    url = f"{api_base.rstrip('/')}/api/recordings"
    headers = {"Authorization": f"Bearer {token}"}
    registered = 0
    for row in rows:
        body = {
            "camera_id": camera_id,
            "file_path": row["file_path"],
            "start_ts_ms": row["start_ts_ms"],
            "end_ts_ms": row["end_ts_ms"],
            "size_mb": row["size_mb"],
            "status": "ready",
        }
        try:
            response = httpx.post(url, json=body, headers=headers, timeout=10.0)
        except httpx.HTTPError as exc:
            print(f"[!] {row['file_path']} 入库失败：{exc}")
            continue
        if response.status_code in (200, 201):
            registered += 1
        else:
            print(f"[!] {row['file_path']} 入库返回 {response.status_code}：{response.text[:200]}")
    print(f"[ok] recordings 入库 {registered}/{len(rows)} 段")
    return registered


def _move_recorded_segment(
    storage: Path,
    camera_id: str,
    base_ms: int,
    segment_seconds: int,
    row: dict,
    run_dir: Path,
    sidecar_seen: set[Path],
) -> dict | None:
    """把一个已完成分段改名落到按起始日期分目录，并追加 segments.csv。"""
    source = run_dir / row["name"]
    if not source.exists():
        return None
    start_ms = base_ms + int(round(float(row["start_s"]) * 1000))
    end_ms = base_ms + int(round(float(row["end_s"]) * 1000))
    if end_ms <= start_ms:
        return None
    duration_s = round((end_ms - start_ms) / 1000, 2)
    target_dir = day_dir(storage, camera_id, start_ms)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / segment_name(camera_id, datetime.fromtimestamp(start_ms / 1000))
    if target.exists():
        target = target.with_name(f"{target.stem}_{start_ms % 1000:03d}.mp4")
    suffix = 1
    while target.exists():
        target = target.with_name(f"{target.stem}_{start_ms % 1000:03d}_{suffix}.mp4")
        suffix += 1
    try:
        source.rename(target)
    except OSError:
        return None
    # ffmpeg 在 -t 到点时偶尔会多吐一个 0.1 秒的空壳尾段，这类片段不算录像、也不入库
    if duration_s < 1.0:
        target.unlink(missing_ok=True)
        print(f"[i] 丢弃过短尾段 {duration_s}s（{target.name}），不计入录像索引")
        return None
    with (target_dir / "segments.csv").open("a", encoding="utf-8") as handle:
        if target_dir not in sidecar_seen:
            handle.write(f"#run,{base_ms},{segment_seconds}\n")
            sidecar_seen.add(target_dir)
        handle.write(f"{target.name},{start_ms},{end_ms}\n")
    return {
        "file_path": f"storage/recordings/{camera_id}/{target_dir.name}/{target.name}",
        "start_ts_ms": start_ms,
        "end_ts_ms": end_ms,
        "duration_s": duration_s,
        "size_mb": round(target.stat().st_size / 1024 / 1024, 2),
    }


def cmd_record(args: argparse.Namespace) -> int:
    """分段录制（支持持续录制与分段增量登记）。

    - ffmpeg 用 ``.tmp_seg_<base_ms>_%03d.mp4`` 录制并实时写 ``-segment_list csv``；
    - 运行期间按 ``--register-interval`` 轮询 segment_list，每完成一段就改名到对应自然日目录、
      追加 segments.csv，并立即 ``POST /api/recordings`` 登记，不再等到录制进程退出才入库；
    - 跨午夜分段按每段 start_ms 归属日期目录；
    - ``--duration 0`` 配合 ``--auto-restart`` 可在 RTSP 断流/源退出后自动重启，形成持续录像。
    """
    ffmpeg = find_tool("ffmpeg", _tool_override(args))
    storage = Path(args.storage)
    camera_id = args.camera_id
    interval = max(0.2, float(getattr(args, "register_interval", 2.0)))
    auto_restart = bool(getattr(args, "auto_restart", False))
    restart_delay = max(0.5, float(getattr(args, "restart_delay", 3.0)))
    token = args.token or os.environ.get("PURRWATCH_TOKEN", "")
    do_register = bool(args.register and token)
    if args.register and not token:
        print("[!] 未提供 --token / PURRWATCH_TOKEN：录像仍会落盘，但不会调用 /api/recordings 注册")
    exit_code = 0

    while True:
        base_epoch = time.time()
        base_ms = int(base_epoch * 1000)
        run_dir = day_dir(storage, camera_id, base_ms)
        run_dir.mkdir(parents=True, exist_ok=True)
        list_csv = run_dir / f".segment_list_{base_ms}.csv"
        pattern = str(run_dir / f".tmp_seg_{base_ms}_%03d.mp4")
        err_log = run_dir / f".ffmpeg_{base_ms}.log"
        ff_args = [
            "-i",
            args.source,
            "-c",
            "copy",
            "-f",
            "segment",
            "-segment_format",
            "mp4",
            "-segment_time",
            str(args.segment),
            "-reset_timestamps",
            "1",
            "-segment_list",
            str(list_csv),
            "-segment_list_type",
            "csv",
            pattern,
        ]
        if args.realtime:
            # 文件源当摄像头用时按实时速度读，墙钟时间才和录像时间对得上
            ff_args = ["-re", *ff_args]
        if args.duration > 0:
            ff_args = ["-t", str(args.duration), *ff_args]
        command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *ff_args]
        print(" ".join(command), flush=True)

        processed: set[str] = set()
        done: list[dict] = []
        sidecar_seen: set[Path] = set()
        user_interrupted = False
        interrupted = False
        stderr_text = ""

        def drain(final: bool = False) -> None:
            if not list_csv.exists():
                return
            for row in read_segment_list(list_csv):
                if row["name"] in processed:
                    continue
                source = run_dir / row["name"]
                if not source.exists():
                    continue
                processed.add(row["name"])
                out = _move_recorded_segment(storage, camera_id, base_ms, args.segment, row, run_dir, sidecar_seen)
                if not out:
                    continue
                done.append(out)
                print(json.dumps(out, ensure_ascii=False), flush=True)
                if do_register:
                    register_segments([out], camera_id, args.api_base, token)

        try:
            err_file = open(err_log, "w", encoding="utf-8", errors="replace")
        except OSError as exc:
            raise SystemExit(f"无法写入 ffmpeg 日志 {err_log}：{exc}") from exc
        try:
            proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=err_file)
        except OSError as exc:
            err_file.close()
            err_log.unlink(missing_ok=True)
            raise SystemExit(f"启动 ffmpeg 失败：{exc}") from exc

        last_poll = 0.0
        try:
            while True:
                if proc.poll() is not None:
                    break
                now = time.time()
                if now - last_poll >= interval:
                    drain(final=False)
                    last_poll = now
                time.sleep(0.2)
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
        except KeyboardInterrupt:
            user_interrupted = True
            interrupted = True
            print("\n[!] 收到中断，正在停止 ffmpeg 并登记已完成的片段...")
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        finally:
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            try:
                err_file.close()
            except Exception:
                pass
            drain(final=True)
            try:
                stderr_text = err_log.read_text(encoding="utf-8", errors="replace")
            except OSError:
                stderr_text = ""
            list_csv.unlink(missing_ok=True)
            for leftover in run_dir.glob(f".tmp_seg_{base_ms}_*.mp4"):
                leftover.unlink(missing_ok=True)
            err_log.unlink(missing_ok=True)

        if proc.returncode not in (0, None) and not user_interrupted:
            interrupted = True
            if not done:
                raise SystemExit(f"ffmpeg 失败（{proc.returncode}）：\n{stderr_text.strip()[:800]}")
            print(f"[!] ffmpeg 中途退出（{proc.returncode}），已保留已录内容：{stderr_text.strip()[:300]}")
        print(
            f"[ok] 本次录制 {len(done)} 段（目标每段 {args.segment}s；增量登记 {len(done) if do_register else 0} 段）",
            flush=True,
        )
        if interrupted:
            exit_code = 1
        if auto_restart and args.duration <= 0 and not user_interrupted:
            print(f"[i] {restart_delay:.1f}s 后自动重新开始录制...", flush=True)
            time.sleep(restart_delay)
            continue
        return exit_code


def cmd_clip(args: argparse.Namespace) -> int:
    ffmpeg = find_tool("ffmpeg", _tool_override(args))
    ffprobe = _ffprobe_for(ffmpeg, _ffprobe_override(args))
    storage = Path(args.storage)

    segments = collect_segments(storage, args.camera_id)
    if not segments:
        raise SystemExit(f"{args.camera_id} 没有任何录像段，先跑 record")
    for segment in segments:
        if segment["end_ts_ms"] is None:
            duration = probe_duration_s(ffprobe, segment["path"])
            segment["end_ts_ms"] = segment["start_ts_ms"] + int((duration or 0) * 1000)

    if args.start_ts_ms:
        target_ts = args.start_ts_ms
    else:
        latest = segments[-1]
        target_ts = latest["start_ts_ms"] + int(args.offset_s * 1000)
        print(f"[i] 没给 --start-ts-ms，用最后一段 + {args.offset_s}s")

    segment = pick_segment(segments, target_ts)
    if segment is None:
        first, last = segments[0]["start_ts_ms"], segments[-1]["end_ts_ms"]
        raise SystemExit(f"时间戳 {target_ts} 不在任何录像段内（覆盖范围 {first} ~ {last}）")

    range_start = target_ts
    range_end = target_ts + max(1, args.duration) * 1000
    run, covered_ms = pick_run(group_runs(segments), range_start, range_end)
    if covered_ms <= 0:
        raise SystemExit(f"{range_start} ~ {range_end} 这段没有录像覆盖")
    if covered_ms < (range_end - range_start):
        print(f"[!] 录像只覆盖了 {covered_ms / 1000:.1f}s / {(range_end - range_start) / 1000:.1f}s，片段会短一些")

    covering = [item for item in run if item["start_ts_ms"] < range_end and item["end_ts_ms"] > range_start]
    offset_s = max(0.0, (target_ts - segment["start_ts_ms"]) / 1000)

    out = clip_path(storage, args.event_id)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = out.parent / f".tmp_{args.event_id}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    parts: list[Path] = []
    for index, item in enumerate(covering):
        local_start = max(0.0, (range_start - item["start_ts_ms"]) / 1000)
        local_len = (min(range_end, item["end_ts_ms"]) - max(range_start, item["start_ts_ms"])) / 1000
        if local_len <= 0.05:
            continue
        part = tmp_dir / f"part_{index:02d}.mp4"
        run_ffmpeg(
            ffmpeg,
            [
                "-ss",
                f"{local_start:.3f}",
                "-i",
                str(item["path"]),
                "-t",
                f"{local_len:.3f}",
                "-c",
                "copy",
                "-avoid_negative_ts",
                "make_zero",
                str(part),
            ],
        )
        parts.append(part)

    if not parts:
        raise SystemExit("落在录像范围里的有效片段为 0 秒，检查 --duration / --start-ts-ms")

    if len(parts) == 1:
        parts[0].replace(out)
    else:
        # 事件时长跨了分段边界：先各截好，再用 concat 拼起来（同源同参数，可以 -c copy）
        list_file = tmp_dir / "concat.txt"
        list_file.write_text(
            "\n".join(f"file '{part.resolve().as_posix()}'" for part in parts),
            encoding="utf-8",
        )
        run_ffmpeg(
            ffmpeg,
            [
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(out),
            ],
        )
    for leftover in sorted(tmp_dir.rglob("*"), reverse=True):
        leftover.unlink(missing_ok=True) if leftover.is_file() else leftover.rmdir()
    tmp_dir.rmdir()

    duration = probe_duration_s(ffprobe, out)
    print(
        json.dumps(
            {
                "event_id": args.event_id,
                "range_start_ts_ms": range_start,
                "range_end_ts_ms": range_end,
                "segments_used": [item["path"].name for item in covering],
                "first_segment": str(segment["path"]),
                "offset_in_first_s": round(offset_s, 3),
                "clip_path": f"storage/clips/{out.name}",
                "clip_duration_s": duration,
                "size_mb": round(out.stat().st_size / 1024 / 1024, 2),
            },
            ensure_ascii=False,
        )
    )
    return 0


def resolve_retention_days(args: argparse.Namespace) -> tuple[int, str]:
    """保留天数：命令行 --days 优先，其次读后台 /api/settings 的 recording_retention_days，最后兜底 7 天。"""
    if args.days is not None:
        return max(1, int(args.days)), "命令行"

    token = args.token or os.getenv("PURRWATCH_TOKEN", "")
    if not token:
        return DEFAULT_RETENTION_DAYS, "兜底（没给 --days 也没 token）"

    try:
        import httpx
    except ImportError:
        print(
            "[!] 缺少 Python 依赖 httpx：使用后台保留天数需要先运行 python -m pip install -r scripts/requirements.txt"
        )
        return DEFAULT_RETENTION_DAYS, "默认"

    url = f"{args.api_base.rstrip('/')}/api/settings"
    try:
        response = httpx.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=10.0)
        if response.status_code == 200:
            days = int(response.json().get("recording_retention_days") or DEFAULT_RETENTION_DAYS)
            return days, "后台设置"
        print(f"[!] 读设置失败（{response.status_code}），按 {DEFAULT_RETENTION_DAYS} 天兜底")
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        print(f"[!] 读设置失败（{exc}），按 {DEFAULT_RETENTION_DAYS} 天兜底")
    return DEFAULT_RETENTION_DAYS, "兜底"


def cmd_cleanup(args: argparse.Namespace) -> int:
    storage = Path(args.storage)
    now_ms = int(time.time() * 1000)
    days, source = resolve_retention_days(args)
    expired = expired_recordings(storage, now_ms, days)
    total_mb = round(sum(path.stat().st_size for path in expired) / 1024 / 1024, 2)

    print(f"保留 {days} 天（来源：{source}），找到 {len(expired)} 个超期录像，合计 {total_mb} MB")
    for path in expired:
        print(f"  - {path}")
    if not expired:
        return 0
    if not args.apply:
        print("\n[dry-run] 未删除。确认真删加 --apply")
        return 0

    removed = 0
    deleted_names = {path.name for path in expired}
    for path in expired:
        try:
            path.unlink()
            removed += 1
        except OSError as exc:
            print(f"  删除失败 {path}: {exc}")

    # 侧车文件里删掉已不存在的行，避免 segments.csv 越积越长
    for sidecar in (storage / "recordings").rglob("segments.csv"):
        lines = sidecar.read_text(encoding="utf-8", errors="ignore").splitlines()
        kept = [
            line for line in lines if not (line and not line.startswith("#") and line.split(",")[0] in deleted_names)
        ]
        if len(kept) != len(lines):
            sidecar.write_text("\n".join(kept) + "\n", encoding="utf-8")

    for directory in sorted(
        (p for p in (storage / "recordings").rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True
    ):
        if any(directory.glob("*.mp4")):
            continue
        (directory / "segments.csv").unlink(missing_ok=True)
        try:
            directory.rmdir()
        except OSError:
            continue
    print(f"[ok] 已删除 {removed}/{len(expired)} 个文件；clips/、snapshots/、reference_images/ 未动")
    return 0


def probe_media_info(ffprobe: str, path: Path) -> dict:
    """一次 ffprobe 拿到时长、码率、字节数，取不到的字段留 None。"""
    command = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration,bit_rate,size",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        data = json.loads(result.stdout or "{}").get("format", {})
    except (subprocess.SubprocessError, ValueError):
        return {"duration_s": None, "bit_rate": None, "size_bytes": None}
    info: dict = {}
    for key, cast in (("duration_s", float), ("bit_rate", int), ("size_bytes", int)):
        source = "duration" if key == "duration_s" else ("bit_rate" if key == "bit_rate" else "size")
        try:
            info[key] = cast(data[source])
        except (KeyError, TypeError, ValueError):
            info[key] = None
    return info


def find_gaps(segments: list[dict], gap_ms: int = 1500) -> list[dict]:
    """找出相邻两段之间的时间缺口（只比较已知 end_ts_ms 的段）。"""
    gaps: list[dict] = []
    ordered = sorted(segments, key=lambda item: item["start_ts_ms"])
    for previous, following in zip(ordered, ordered[1:]):
        end = previous.get("end_ts_ms")
        if end is None:
            continue
        delta = following["start_ts_ms"] - end
        if delta > gap_ms:
            gaps.append(
                {
                    "prev": previous["path"].name,
                    "next": following["path"].name,
                    "gap_ms": delta,
                }
            )
    return gaps


def storage_usage(storage: Path) -> dict:
    """统计录像与片段占用的文件数与 MB，目录不存在就当 0。"""
    usage = {"recordings_files": 0, "recordings_mb": 0.0, "clips_files": 0, "clips_mb": 0.0}
    for key, sub in (("recordings", "recordings"), ("clips", "clips")):
        root = storage / sub
        if not root.exists():
            continue
        for path in root.rglob("*.mp4"):
            try:
                size = path.stat().st_size
            except OSError:
                continue
            usage[f"{key}_files"] += 1
            usage[f"{key}_mb"] += size / 1024 / 1024
    usage["recordings_mb"] = round(usage["recordings_mb"], 2)
    usage["clips_mb"] = round(usage["clips_mb"], 2)
    return usage


def cmd_check(args: argparse.Namespace) -> int:
    """检查录像质量：码率上限、占用空间、同一次录制内是否断流。"""
    ffmpeg = find_tool("ffmpeg", _tool_override(args))
    ffprobe = _ffprobe_for(ffmpeg, _ffprobe_override(args))
    storage = Path(args.storage)
    segments = collect_segments(storage, args.camera_id)
    if not segments:
        raise SystemExit(f"{args.camera_id} 下没有任何录像段，先跑 record")

    problems: list[str] = []
    rows: list[dict] = []
    for segment in segments:
        info = probe_media_info(ffprobe, segment["path"])
        if segment.get("end_ts_ms") is None and info.get("duration_s"):
            segment["end_ts_ms"] = segment["start_ts_ms"] + int(info["duration_s"] * 1000)
        bitrate_mbps = round(info["bit_rate"] / 1e6, 3) if info.get("bit_rate") else None
        row = {
            "file": segment["path"].name,
            "start_ts_ms": segment["start_ts_ms"],
            "duration_s": round(info["duration_s"], 2) if info.get("duration_s") else None,
            "size_mb": round(info["size_bytes"] / 1024 / 1024, 2) if info.get("size_bytes") else None,
            "bitrate_mbps": bitrate_mbps,
        }
        rows.append(row)
        if row["duration_s"] is not None and row["duration_s"] < 1.0:
            problems.append(f"{row['file']} 只有 {row['duration_s']}s，疑似空壳尾段，应从录像索引里清掉")
        if bitrate_mbps is not None and bitrate_mbps > args.max_bitrate_mbps:
            problems.append(f"{row['file']} 码率 {bitrate_mbps}Mbps 超过上限 {args.max_bitrate_mbps}Mbps")

    runs = group_runs(segments)
    gaps: list[dict] = []
    for run in runs:
        found = find_gaps(run, int(args.gap_s * 1000))
        gaps.extend(found)
        for gap in found:
            problems.append(f"{gap['prev']} → {gap['next']} 缺口 {gap['gap_ms'] / 1000:.2f}s（超过 {args.gap_s}s）")

    usage = storage_usage(storage)
    print(f"[i] 摄像头 {args.camera_id}：{len(segments)} 段，分属 {len(runs)} 次录制")
    print(
        f"[i] 时间范围：{rows[0]['start_ts_ms']} → {rows[-1]['start_ts_ms'] + int((rows[-1]['duration_s'] or 0) * 1000)}"
    )
    print(
        f"[i] 占用：录像 {usage['recordings_files']} 个文件 {usage['recordings_mb']}MB，"
        f"片段 {usage['clips_files']} 个 {usage['clips_mb']}MB"
    )
    for row in rows:
        print(
            f"  {row['file']}  {row['duration_s']}s  {row['size_mb']}MB  "
            f"{(str(row['bitrate_mbps']) + 'Mbps') if row['bitrate_mbps'] else '码率未知'}"
        )
    if gaps:
        print(f"[!] 断流 {len(gaps)} 处：")
        for gap in gaps:
            print(f"  {gap['prev']} → {gap['next']}  {gap['gap_ms'] / 1000:.2f}s")

    total_mbps = sum(row["bitrate_mbps"] or 0 for row in rows)
    avg = round(total_mbps / len(rows), 3) if rows else 0
    print(f"[i] 平均码率 {avg}Mbps（上限 {args.max_bitrate_mbps}Mbps）")
    print("判定：" + ("通过" if not problems else f"不通过（{len(problems)} 项）"))
    for problem in problems:
        print("  - " + problem)

    if args.json:
        payload = {
            "camera_id": args.camera_id,
            "segments": rows,
            "runs": len(runs),
            "gaps": gaps,
            "storage": usage,
            "avg_bitrate_mbps": avg,
            "max_bitrate_mbps": args.max_bitrate_mbps,
            "pass": not problems,
            "problems": problems,
        }
        Path(args.json).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"结果已写入 {args.json}")
    return 0 if not problems else 1


def cmd_list(args: argparse.Namespace) -> int:
    storage = Path(args.storage)
    try:
        ffprobe = _ffprobe_for(find_tool("ffmpeg", _tool_override(args)), _ffprobe_override(args))
    except SystemExit:
        ffprobe = ""
        print("[i] 没找到 ffprobe，时长列显示为 ?")

    def show(title: str, paths: list[Path]) -> None:
        print(f"\n{title}（{len(paths)} 个）")
        if not paths:
            print("  （空）")
            return
        for path in paths:
            duration = probe_duration_s(ffprobe, path) if ffprobe else None
            size_mb = round(path.stat().st_size / 1024 / 1024, 2)
            print(f"  {path.relative_to(storage).as_posix():<60} {size_mb:>8} MB  {duration if duration else '?'}s")

    show("录像", sorted((storage / "recordings").rglob("*.mp4")) if (storage / "recordings").exists() else [])
    show("事件片段", sorted((storage / "clips").glob("*.mp4")) if (storage / "clips").exists() else [])
    return 0


# ------------------------------------------------------------------ 入口
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="PurrWatch 录像/片段脚本（FFmpeg）")
    parser.add_argument("--storage", default=str(DEFAULT_STORAGE), help="storage 根目录，默认仓库下 storage/")
    parser.add_argument("--ffmpeg", default=None, help="ffmpeg.exe 完整路径（默认自动查找）")
    parser.add_argument(
        "--ffprobe",
        default=os.environ.get("FFPROBE_EXE"),
        help="ffprobe.exe 完整路径（默认与 ffmpeg 同目录/PATH/winget 自动查找，或环境变量 FFPROBE_EXE）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_test = sub.add_parser("testvideo", help="生成测试视频")
    p_test.add_argument("--out", default=str(DEFAULT_STORAGE / "test" / "pattern.mp4"))
    p_test.add_argument("--duration", type=int, default=120)
    p_test.add_argument("--size", default="640x360")
    p_test.add_argument("--fps", type=int, default=25)
    p_test.set_defaults(func=cmd_testvideo)

    p_record = sub.add_parser("record", help="分段录制")
    p_record.add_argument("--source", required=True, help="文件路径或 rtsp:// 地址")
    p_record.add_argument("--camera-id", default=DEFAULT_CAMERA)
    p_record.add_argument("--segment", type=int, default=DEFAULT_SEGMENT_S, help="每段秒数，契约建议 60~120")
    p_record.add_argument("--duration", type=int, default=0, help="总时长秒数，0 表示录到源结束/Ctrl+C")
    p_record.add_argument(
        "--realtime", action="store_true", help="按实时速度读源（文件源当摄像头用时加这个，墙钟时间才和录像时间对齐）"
    )
    p_record.add_argument(
        "--register",
        action="store_true",
        help="录完调 POST /api/recordings 入库（需要 --token 或环境变量 PURRWATCH_TOKEN）",
    )
    p_record.add_argument("--token", default=os.environ.get("PURRWATCH_TOKEN", ""), help="后台 Bearer token")
    p_record.add_argument("--api-base", default=DEFAULT_API_BASE, help="后台地址，默认 http://127.0.0.1:8000")
    p_record.add_argument(
        "--register-interval",
        type=float,
        default=2.0,
        help="轮询 segment_list 并增量登记新分段的间隔秒数，默认 2.0（运行中即可在回放刷新看到）",
    )
    p_record.add_argument(
        "--auto-restart",
        action="store_true",
        help="持续录制（--duration 0）时 ffmpeg 退出/断流后自动重启，默认关闭",
    )
    p_record.add_argument("--restart-delay", type=float, default=3.0, help="自动重启前等待秒数，默认 3.0")
    p_record.set_defaults(func=cmd_record)

    p_clip = sub.add_parser("clip", help="按事件时间截取片段")
    p_clip.add_argument("--camera-id", default=DEFAULT_CAMERA)
    p_clip.add_argument("--event-id", required=True)
    p_clip.add_argument("--start-ts-ms", type=int, default=0, help="事件起始时间（epoch 毫秒）")
    p_clip.add_argument("--offset-s", type=float, default=0.0, help="不给 start-ts-ms 时，从最后一段的这个偏移开始")
    p_clip.add_argument("--duration", type=int, default=DEFAULT_DURATION_S)
    p_clip.set_defaults(func=cmd_clip)

    p_clean = sub.add_parser("cleanup", help="清理超期录像")
    p_clean.add_argument("--days", type=int, default=None, help="保留天数；不给就读后台 /api/settings，再兜底 7")
    p_clean.add_argument("--token", default="", help="后台 token（默认读环境变量 PURRWATCH_TOKEN）")
    p_clean.add_argument("--api-base", default=DEFAULT_API_BASE, help="后台地址，默认 http://127.0.0.1:8000")
    p_clean.add_argument("--apply", action="store_true", help="真删；不加只演练")
    p_clean.set_defaults(func=cmd_cleanup)

    p_check = sub.add_parser("check", help="检查录像码率、占用与断流")
    p_check.add_argument("--camera-id", default=DEFAULT_CAMERA)
    p_check.add_argument("--max-bitrate-mbps", type=float, default=3.0, help="单路码率上限，契约约 2.5~3Mbps，默认 3.0")
    p_check.add_argument("--gap-s", type=float, default=1.5, help="相邻段允许的最大缺口秒数，默认 1.5")
    p_check.add_argument("--json", default="", help="把结果写入指定 json 文件")
    p_check.set_defaults(func=cmd_check)

    p_list = sub.add_parser("list", help="列出录像与片段")
    p_list.set_defaults(func=cmd_list)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
