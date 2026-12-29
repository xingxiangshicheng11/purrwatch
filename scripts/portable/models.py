"""Model manifest loading, location and SHA256 verification (desktop PT / Pi NCNN)."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

DEFAULT_MANIFEST = Path("deploy") / "portable" / "model_manifest.json"


@dataclass
class ModelVerification:
    model_id: str
    kind: str
    status: str  # pass | fail | warn
    path: str | None
    detail: str
    expected_sha256: dict[str, str] = field(default_factory=dict)
    actual_sha256: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "kind": self.kind,
            "status": self.status,
            "path": self.path,
            "detail": self.detail,
            "expected_sha256": self.expected_sha256,
            "actual_sha256": self.actual_sha256,
        }


def sha256_file(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(root: Path, path: str | Path | None = None) -> dict[str, Any]:
    target = Path(path) if path else Path(root) / DEFAULT_MANIFEST
    if not target.is_file():
        raise FileNotFoundError(f"模型清单不存在: {target}")
    data = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("models"), dict):
        raise ValueError(f"模型清单格式无效: {target}")
    return data


def _bounded_search_dirs(base: Path, target_name: str, max_depth: int = 3, max_entries: int = 1500) -> list[Path]:
    """Find directories named target_name under base, skipping venv/node_modules/cache trees."""
    found: list[Path] = []
    skip_names = {".venv", "node_modules", ".git", "__pycache__", "storage", "outputs", "site-packages"}
    if not base.is_dir():
        return found
    start_depth = len(base.parts)
    visited = 0
    for current, dirs, _files in os.walk(base):
        visited += 1
        if visited > max_entries:
            break
        current_path = Path(current)
        depth = len(current_path.parts) - start_depth
        dirs[:] = [name for name in dirs if name not in skip_names and not name.startswith(".")]
        if current_path.name == target_name:
            found.append(current_path)
            dirs[:] = []
            continue
        if depth >= max_depth:
            dirs[:] = []
    return found


def _candidate_paths(
    root: Path, entry: Mapping[str, Any], env: Mapping[str, str], override: str | Path | None
) -> list[Path]:
    candidates: list[Path] = []
    if override:
        candidates.append(Path(override).expanduser())
    for env_name in entry.get("env", []) or []:
        raw = str(env.get(env_name, "")).strip()
        if raw:
            candidates.append(Path(raw).expanduser())
    for raw in entry.get("candidates", []) or []:
        candidates.append(Path(os.path.expandvars(str(raw))).expanduser())
    for raw in entry.get("ancestor_candidates", []) or []:
        relative = Path(str(raw))
        candidates.append(Path(root) / relative)
        for ancestor in Path(root).resolve().parents[:4]:
            candidates.append(ancestor / relative)
    search_name = entry.get("search_dir_name")
    if search_name:
        for raw in entry.get("search_dirs", []) or []:
            base = Path(os.path.expandvars(str(raw))).expanduser()
            candidates.extend(_bounded_search_dirs(base, str(search_name)))
    # Deduplicate preserving order; relative candidates resolve against repo root.
    resolved: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        path = candidate if candidate.is_absolute() else Path(root) / candidate
        key = str(path.expanduser().resolve()) if path.exists() else str(path)
        if key in seen:
            continue
        seen.add(key)
        resolved.append(path)
    return resolved


def _verify_file(path: Path, expected: Mapping[str, Any]) -> tuple[str, str, str, dict[str, str]]:
    actual = sha256_file(path)
    expected_hash = str(expected.get("sha256", "")).lower()
    expected_size = expected.get("size")
    problems: list[str] = []
    if actual.lower() != expected_hash:
        problems.append(f"模型 SHA256 不一致: {path.name} 实际 {actual}，期望 {expected_hash}")
    if expected_size is not None and path.stat().st_size != int(expected_size):
        problems.append(f"模型大小不一致: {path.name} 实际 {path.stat().st_size}，期望 {expected_size}")
    if problems:
        return "fail", "；".join(problems), actual, expected_hash
    return "pass", f"SHA256 校验通过: {path.name} ({actual[:12]}...)", actual, expected_hash


def verify_model(
    model_id: str,
    *,
    root: Path,
    manifest: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
    override: str | Path | None = None,
) -> ModelVerification:
    env = os.environ if env is None else env
    if manifest is None:
        manifest = load_manifest(root)
    models = manifest.get("models", {})
    if model_id not in models:
        return ModelVerification(model_id, "unknown", "fail", None, f"模型清单中没有 {model_id}")
    entry = models[model_id]
    kind = str(entry.get("kind", "file"))
    candidates = _candidate_paths(root, entry, env, override)
    existing = [path for path in candidates if path.exists()]
    if not existing:
        tried = ", ".join(str(p) for p in candidates[:6]) or "(无候选路径)"
        return ModelVerification(
            model_id,
            kind,
            "fail",
            None,
            f"缺少模型 {model_id}；可通过环境变量/--model-dir 指定。已尝试: {tried}",
        )
    if kind == "file":
        path = existing[0]
        if not path.is_file():
            return ModelVerification(model_id, kind, "fail", str(path), f"模型路径不是文件: {path}")
        expected = entry.get("files", {}).get(path.name) or {
            "sha256": entry.get("sha256", ""),
            "size": entry.get("size"),
        }
        status, detail, actual, expected_hash = _verify_file(path, expected)
        return ModelVerification(
            model_id,
            kind,
            status,
            str(path),
            detail,
            {path.name: expected_hash},
            {path.name: actual},
        )
    # Directory-based NCNN model: verify all required files in each candidate directory.
    files_spec = entry.get("files", {})
    first_error: ModelVerification | None = None
    for directory in existing:
        if not directory.is_dir():
            continue
        expected_hashes: dict[str, str] = {}
        actual_hashes: dict[str, str] = {}
        problems: list[str] = []
        for filename, spec in files_spec.items():
            target = directory / filename
            if not target.is_file():
                problems.append(f"缺少 {filename}")
                continue
            status, detail, actual, expected_hash = _verify_file(target, spec)
            expected_hashes[filename] = expected_hash
            actual_hashes[filename] = actual
            if status != "pass":
                problems.append(detail)
        if problems:
            error = ModelVerification(
                model_id,
                kind,
                "fail",
                str(directory),
                "；".join(problems),
                expected_hashes,
                actual_hashes,
            )
            first_error = first_error or error
            continue
        return ModelVerification(
            model_id,
            kind,
            "pass",
            str(directory),
            f"NCNN 模型目录 SHA256 全部通过（{len(files_spec)} 个文件）: {directory}",
            expected_hashes,
            actual_hashes,
        )
    if first_error is not None:
        return first_error
    return ModelVerification(model_id, kind, "fail", None, f"未找到有效的模型目录: {model_id}")


def verify_models(
    root: Path,
    *,
    model_ids: list[str] | None = None,
    manifest: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
) -> list[ModelVerification]:
    if manifest is None:
        manifest = load_manifest(root)
    ids = list(manifest.get("models", {}).keys()) if model_ids is None else model_ids
    return [verify_model(model_id, root=root, manifest=manifest, env=env) for model_id in ids]


def find_model_path(model_id: str, *, root: Path, env: Mapping[str, str] | None = None) -> Path | None:
    result = verify_model(model_id, root=root, env=env)
    return Path(result.path) if result.path else None
