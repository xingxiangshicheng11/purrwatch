import importlib.util
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "check_pr_body.py"
TEMPLATE_PATH = Path(__file__).resolve().parents[2] / ".github" / "pull_request_template.md"

spec = importlib.util.spec_from_file_location("check_pr_body", SCRIPT_PATH)
assert spec is not None and spec.loader is not None
check_pr_body = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_pr_body)

VALID_BODY = """## 1. 变更背景与目标
需要让 PR 描述清晰说明实际改动和效果，方便评审与交接。

## 2. 改了什么（文件/模块/接口/逻辑，改前 → 改后）
在 backend/app/services/ingest.py 中增加水盆区域重量下降融合判断，改前只生成饮水事件，改后超过阈值生成异常事件和告警。

## 3. 改完后的实际效果（行为变化/演示步骤/接口示例）
水盆区域事件期间重量下降达到阈值时，后台生成异常事件并推送 WebSocket 告警。

## 4. 验证方式与结果
运行 pytest 全部通过，并手工验证事件生成和告警推送结果正常。

## 5. 影响范围与兼容性
新增活动记录表并同步更新接口契约文档，不影响现有接口字段。
"""


def test_valid_pr_body_passes():
    assert check_pr_body.validate_pr_body(VALID_BODY) == []


def test_missing_sections_reported():
    errors = check_pr_body.validate_pr_body("## 1. 变更背景与目标\n这是一个很长的背景说明用于通过长度校验。\n")
    assert any("缺少必填章节：改了什么" in error for error in errors)
    assert any("缺少必填章节：改完后的实际效果" in error for error in errors)
    assert any("缺少必填章节：验证方式与结果" in error for error in errors)
    assert any("缺少必填章节：影响范围与兼容性" in error for error in errors)


def test_empty_or_vague_sections_reported():
    body = """## 1. 变更背景与目标
优化
## 2. 改了什么
修改代码
## 3. 改完后的实际效果
已完善
## 4. 验证方式与结果
已测试
## 5. 影响范围与兼容性
无
"""
    errors = check_pr_body.validate_pr_body(body)
    assert len(errors) == 5
    assert all("章节内容为空或不完整" in error for error in errors)


def test_empty_body_reported():
    errors = check_pr_body.validate_pr_body("   ")
    assert errors == ["PR 描述为空，请按 .github/pull_request_template.md 填写"]


def test_pr_template_requires_filling():
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    errors = check_pr_body.validate_pr_body(template)
    assert len(errors) == 5
