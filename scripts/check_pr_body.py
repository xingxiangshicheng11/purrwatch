from __future__ import annotations

import os
import re
import sys
from pathlib import Path

REQUIRED_SECTIONS: dict[str, tuple[str, int]] = {
    "变更背景与目标": ("变更背景", 10),
    "改了什么": ("改了什么", 20),
    "改完后的实际效果": ("实际效果", 20),
    "验证方式与结果": ("验证", 10),
    "影响范围与兼容性": ("影响范围", 10),
}
COMMENT_PATTERN = re.compile(r"<!--.*?-->", re.S)
HEADING_PATTERN = re.compile(r"^##\s+(.+?)\s*$")
MEANINGFUL_CHAR_PATTERN = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")


def _extract_sections(body: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current: str | None = None
    lines: list[str] = []
    for line in body.splitlines():
        match = HEADING_PATTERN.match(line)
        if match:
            if current is not None:
                sections[current] = "\n".join(lines)
            current = match.group(1).strip()
            lines = []
        elif current is not None:
            lines.append(line)
    if current is not None:
        sections[current] = "\n".join(lines)
    return sections


def _meaningful_length(text: str) -> int:
    cleaned = COMMENT_PATTERN.sub("", text)
    return len(MEANINGFUL_CHAR_PATTERN.findall(cleaned))


def validate_pr_body(body: str) -> list[str]:
    if not body or not body.strip():
        return ["PR 描述为空，请按 .github/pull_request_template.md 填写"]
    sections = _extract_sections(body)
    errors: list[str] = []
    for name, (keyword, min_chars) in REQUIRED_SECTIONS.items():
        matched = [content for heading, content in sections.items() if keyword in heading]
        if not matched:
            errors.append(f"缺少必填章节：{name}")
            continue
        length = max(_meaningful_length(content) for content in matched)
        if length < min_chars:
            errors.append(f"章节内容为空或不完整：{name}（至少需要 {min_chars} 个有效字符）")
    return errors


def _read_body() -> str:
    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
        return path.read_text(encoding="utf-8-sig")
    env_body = os.getenv("PR_BODY")
    if env_body is not None:
        return env_body
    return sys.stdin.read()


def main() -> int:
    body = _read_body()
    errors = validate_pr_body(body)
    if errors:
        print("PR 描述不符合团队规范：", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        print(
            "请按 .github/pull_request_template.md 补充：变更背景与目标、改了什么（改前→改后）、"
            "改完后的实际效果、验证方式与结果、影响范围与兼容性。",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
