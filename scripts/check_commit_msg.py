from __future__ import annotations

import re
import sys
from pathlib import Path

CONVENTIONAL_PATTERN = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)"
    r"(\([a-z0-9][a-z0-9._/-]*\))?!?: .+$"
)
ALLOWED_PREFIXES = ("Merge ", "Revert ", "fixup! ", "squash! ", "amend! ")


def extract_subject(message: str) -> str:
    for line in message.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        return stripped
    return ""


def validate_message(message: str) -> str | None:
    subject = extract_subject(message)
    if not subject:
        return "提交信息不能为空"
    if subject.startswith(ALLOWED_PREFIXES):
        return None
    if CONVENTIONAL_PATTERN.match(subject):
        return None
    return (
        "提交信息不符合 Conventional Commits 规范：\n"
        f"  当前标题：{subject}\n"
        "  正确格式：<type>(<scope>): <subject>\n"
        "  允许的 type：feat, fix, docs, style, refactor, perf, test, build, ci, chore, revert\n"
        "  示例：feat(backend): 新增系统设置与 ROI 配置接口"
    )


def main() -> int:
    if len(sys.argv) < 2:
        print("用法：python scripts/check_commit_msg.py <commit-msg-file>", file=sys.stderr)
        return 2
    path = Path(sys.argv[1])
    if not path.exists():
        print(f"找不到提交信息文件：{path}", file=sys.stderr)
        return 2
    message = path.read_text(encoding="utf-8-sig", errors="replace")
    error = validate_message(message)
    if error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
