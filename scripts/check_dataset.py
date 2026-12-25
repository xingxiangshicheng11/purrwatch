"""数据集自检：检查 data/cat_gallery 与 data/test_videos 是否符合分工文档口径。

用法（在仓库根目录）：
    python scripts/check_dataset.py

只依赖标准库；装了 ffprobe 就用它读时长，否则读 MP4 的 mvhd 时长。
"""

from __future__ import annotations

import re
import struct
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
GALLERY = DATA / "cat_gallery"
VIDEOS = DATA / "test_videos"

CAT_MIN, CAT_TARGET = 3, 5
VIDEO_MIN, VIDEO_TARGET = 8, 12
DUR_MIN, DUR_MAX = 10.0, 30.0
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
VID_EXT = {".mp4", ".mov", ".mkv", ".avi"}
RE_IMG = re.compile(r"^cat_(\d+)_(\d{2})_(front|side|top|coat|back)_(day|night)\.(jpg|jpeg|png|webp)$")
RE_VID = re.compile(r"^V(\d{2})_([a-z0-9_]+)\.(mp4|mov|mkv|avi)$")
REQUIRED_TAGS = {
    "eating": "进食",
    "drinking": "饮水",
    "shared": "共用食盆/身份不确定",
    "occlusion": "遮挡",
    "night": "夜视",
}


def mp4_duration(path: Path) -> float | None:
    """尽量不依赖 ffprobe：读 mvhd 里的 timescale/duration。"""
    try:
        with path.open("rb") as f:
            head = f.read(4096)
            if b"mvhd" not in head:
                return None
            f.seek(0)
            data = f.read(2 * 1024 * 1024)
        idx = data.find(b"mvhd")
        if idx < 0:
            return None
        version = data[idx + 4]
        if version == 0:
            scale, dur = struct.unpack(">II", data[idx + 16 : idx + 24])
        else:
            scale, dur = struct.unpack(">IQ", data[idx + 24 : idx + 36])
        return round(dur / scale, 1) if scale else None
    except OSError:
        return None


def ffprobe_duration(path: Path) -> float | None:
    try:
        out = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=nw=1:nk=1",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        return round(float(out.stdout.strip()), 1)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def duration_of(path: Path) -> float | None:
    return ffprobe_duration(path) or mp4_duration(path)


def rel(p: Path) -> str:
    return str(p.relative_to(ROOT)).replace("\\", "/")


def main() -> int:
    problems: list[str] = []
    notes: list[str] = []

    print(f"数据目录：{DATA}")
    if not DATA.exists():
        print("!! data/ 不存在，先按 docs/datasets/README.md 建目录")
        return 1

    # ---------- 参考图 ----------
    print("\n[参考图] cat_gallery/")
    total_imgs = 0
    cats = sorted([d for d in GALLERY.iterdir() if d.is_dir()]) if GALLERY.exists() else []
    if not cats:
        problems.append("cat_gallery/ 下没有任何 cat_N/ 目录")
    for d in cats:
        imgs = sorted([p for p in d.iterdir() if p.suffix.lower() in IMG_EXT])
        total_imgs += len(imgs)
        night = [p for p in imgs if p.stem.endswith("night")]
        bad = [p.name for p in imgs if not RE_IMG.match(p.name)]
        line = f"  {d.name}: {len(imgs)} 张（夜视 {len(night)}）"
        if len(imgs) < CAT_MIN:
            line += f"  ← 不足最低 {CAT_MIN} 张"
            problems.append(f"{d.name} 参考图 {len(imgs)} 张，少于 {CAT_MIN}")
        elif len(imgs) < CAT_TARGET:
            line += f"  ← 未达建议 {CAT_TARGET} 张"
        if not night:
            problems.append(f"{d.name} 缺夜视参考图（*_night.jpg）")
        if bad:
            problems.append(f"{d.name} 命名不合规：{', '.join(bad)}")
        print(line)
        for b in bad:
            print(f"      命名不合规：{b}")

    # ---------- 测试视频 ----------
    print("\n[测试视频] test_videos/")
    vids = sorted([p for p in VIDEOS.iterdir() if p.suffix.lower() in VID_EXT]) if VIDEOS.exists() else []
    if not vids:
        problems.append("test_videos/ 下没有视频")
    if len(vids) < VIDEO_MIN:
        problems.append(f"视频 {len(vids)} 段，少于最低 {VIDEO_MIN} 段")
    for p in vids:
        dur = duration_of(p)
        size = round(p.stat().st_size / 1024 / 1024, 1)
        flag = ""
        if not RE_VID.match(p.name):
            flag = "  ← 命名不合规"
            problems.append(f"命名不合规：{p.name}")
        if dur is None:
            flag += "  ← 读不到时长"
        elif not DUR_MIN <= dur <= DUR_MAX:
            flag += f"  ← 时长 {dur}s 不在 {DUR_MIN:.0f}~{DUR_MAX:.0f}s"
            problems.append(f"{p.name} 时长 {dur}s 超出 10~30s")
        elif dur < DUR_MIN:
            problems.append(f"{p.name} 时长 {dur}s 太短")
        print(f"  {p.name:42s} {str(dur) + 's':>7s} {size:>6.1f}MB{flag}")

    names = " ".join(p.name.lower() for p in vids)
    print("\n[场景覆盖]")
    for tag, cn in REQUIRED_TAGS.items():
        ok = tag in names
        print(f"  {'✓' if ok else '×'} {cn}（关键字 {tag}）")
        if not ok:
            problems.append(f"缺场景：{cn}（文件名需含 {tag}）")

    # ---------- 索引表 ----------
    print("\n[索引表] docs/datasets/数据索引表.csv")
    index = ROOT / "docs" / "datasets" / "数据索引表.csv"
    rows = 0
    if index.exists():
        lines = [ln for ln in index.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
        rows = max(len(lines) - 1, 0)
        filled = [ln for ln in lines[1:] if ln.split(",")[1].strip()]
        print(f"  已填 {len(filled)} 行 / 预置 {rows} 行")
        if len(filled) and len(filled) != len(vids) + total_imgs:
            notes.append(f"索引表已填 {len(filled)} 行，实际入库 {len(vids) + total_imgs} 个文件，需对齐")
    else:
        problems.append("docs/datasets/数据索引表.csv 不存在")

    # ---------- 结论 ----------
    print("\n[结论]")
    if problems:
        for i, p in enumerate(problems, 1):
            print(f"  {i}. {p}")
    else:
        print("  全部达标，可以通知 AI 视觉服务模块异步验收")
    for n in notes:
        print(f"  提示：{n}")

    report = DATA / "_数据集自检报告.txt"
    report.write_text(
        "\n".join(["问题："] + (problems or ["无"]) + ["", "提示："] + (notes or ["无"])),
        encoding="utf-8",
    )
    print(f"\n报告已写入 {rel(report)}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
