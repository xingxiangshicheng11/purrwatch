from app.identity import IdentityRecognizer


def test_disabled_identity_returns_unknown(tmp_path):
    recognizer = IdentityRecognizer(tmp_path, enabled=False)
    assert recognizer.enabled is False
    result = recognizer.result(1)
    assert result.cat_id == "unknown"
    assert result.identity == "uncertain"


def test_enabled_but_empty_gallery_degrades_gracefully(tmp_path):
    gallery = tmp_path / "refs"
    (gallery / "cat_a").mkdir(parents=True)  # 空目录
    recognizer = IdentityRecognizer(gallery, enabled=True)
    assert recognizer.enabled is False
    assert recognizer.result(1).cat_id == "unknown"
    # 识别关闭时 update 为空操作，不抛异常
    recognizer.update(None, [], 0)


def test_missing_gallery_dir_degrades_gracefully(tmp_path):
    recognizer = IdentityRecognizer(tmp_path / "does_not_exist", enabled=True)
    assert recognizer.enabled is False


def test_recognizer_rejects_unsupported_model(tmp_path):
    gallery = tmp_path / "refs"
    (gallery / "cat_a").mkdir(parents=True)
    # 放一个假图片文件，确保流程走到模型检查
    (gallery / "cat_a" / "01.jpg").write_bytes(b"not-a-real-image")
    recognizer = IdentityRecognizer(gallery, enabled=True, model_name="osnet_x0_25")
    assert recognizer.enabled is False
