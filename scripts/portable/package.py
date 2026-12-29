"""Build an isolated Raspberry Pi deployment tarball + SHA256 checksum.

Only source/config templates/scripts/docs are packaged; model weights, videos,
databases, .env, local.json, logs, storage and venv/node_modules are excluded.
"""

from __future__ import annotations

import gzip
import tarfile
from pathlib import Path

from .models import sha256_file

PACKAGE_PATTERNS = (
    "ai-service/app/*.py",
    "ai-service/configs/*.yaml",
    "ai-service/configs/README.md",
    "ai-service/requirements-heavy.txt",
    "ai-service/requirements-dev.txt",
    "scripts/__init__.py",
    "scripts/camera_heartbeat.py",
    "scripts/portable/*.py",
    "scripts/portable_cli.py",
    "deploy/portable/model_manifest.json",
    "deploy/portable/deploy.env.example",
    "deploy/portable/pi/*",
    "docs/P1_1_PORTABLE_DEPLOYMENT.md",
)
FORBIDDEN_NAMES = {
    "local.json",
    ".env",
    ".env.local",
}
FORBIDDEN_SUFFIXES = (".log", ".pid", ".state", ".db", ".sqlite3", ".pt", ".onnx", ".bin", ".mp4")


def _is_forbidden(path: Path) -> bool:
    name = path.name.lower()
    if name in FORBIDDEN_NAMES or name.endswith(FORBIDDEN_SUFFIXES) or "token" in name or "secret" in name:
        return True
    parts = {part.lower() for part in path.parts}
    return bool(parts & {"__pycache__", ".git", ".venv", "node_modules"})


def collect_package_files(root: Path) -> list[Path]:
    root = Path(root).resolve()
    files: set[Path] = set()
    for pattern in PACKAGE_PATTERNS:
        for path in root.glob(pattern):
            if not path.is_file() or _is_forbidden(path):
                continue
            # deploy/portable/pi/* can match dirs; keep files only; exclude local.example? keep (placeholder only).
            files.add(path)
    # Exclude out-of-scope extensions unless explicitly allowed (e.g. .example.json is allowed).
    allowed_suffixes = {".py", ".yaml", ".yml", ".json", ".sh", ".md", ".txt", ".in", ".example"}
    filtered = [p for p in files if p.suffix.lower() in allowed_suffixes or p.name.endswith(".example")]
    return sorted(filtered, key=lambda p: p.relative_to(root).as_posix())


def build_pi_package(
    root: Path,
    *,
    name: str = "purrwatch_p1_1_deployment_20261229",
    out_dir: str | Path | None = None,
) -> dict[str, object]:
    root = Path(root).resolve()
    target_dir = Path(out_dir) if out_dir else root / "storage" / "portable" / "dist"
    if not target_dir.is_absolute():
        target_dir = root / target_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    archive = target_dir / f"{name}.tar.gz"
    checksum_file = target_dir / f"{name}.tar.gz.sha256"
    files = collect_package_files(root)
    if not files:
        raise RuntimeError(f"未找到可打包文件: {root}")
    # Deterministic gzip/tar (mtime=0, normalized owner/mode) for reproducible SHA256.
    with archive.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w") as tar:
                for path in files:
                    rel = path.relative_to(root).as_posix()
                    info = tar.gettarinfo(str(path), arcname=rel)
                    info.uid = 0
                    info.gid = 0
                    info.uname = ""
                    info.gname = ""
                    info.mtime = 0
                    info.mode = 0o755 if path.suffix == ".sh" else 0o644
                    with path.open("rb") as handle:
                        tar.addfile(info, handle)
    digest = sha256_file(archive)
    checksum_file.write_text(f"{digest}  {archive.name}\n", encoding="utf-8", newline="\n")
    return {
        "archive": str(archive),
        "checksum_file": str(checksum_file),
        "sha256": digest,
        "size_bytes": archive.stat().st_size,
        "file_count": len(files),
        "files": [path.relative_to(root).as_posix() for path in files],
    }


def verify_checksum_file(checksum_file: Path, base_dir: Path | None = None) -> tuple[bool, str]:
    line = checksum_file.read_text(encoding="utf-8").strip().splitlines()[0]
    expected, name = line.split(None, 1)
    target = (base_dir or checksum_file.parent) / name.strip()
    if not target.is_file():
        return False, f"缺少文件: {target}"
    actual = sha256_file(target)
    if actual.lower() == expected.lower():
        return True, f"SHA256 校验通过: {name.strip()}"
    return False, f"SHA256 不一致: 期望 {expected}, 实际 {actual}"
