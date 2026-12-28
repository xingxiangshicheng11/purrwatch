from pathlib import Path

import pytest

from app.config import ConfigError, load_config, parse_config

CONFIG_DIR = Path(__file__).resolve().parents[1] / "configs"


def test_load_cam_bowls():
    cfg = load_config(CONFIG_DIR / "cam_bowls.yaml")
    assert cfg.camera_id == "cam_bowls"
    assert set(cfg.zones) == {"food", "water", "forbidden"}
    assert cfg.zones["food"][0] == (0.10, 0.55)
    assert cfg.zone_topic() == "pet/ai/cam_bowls/zone"
    assert cfg.event_topic() == "pet/ai/cam_bowls/event"
    assert cfg.mqtt.client_id == "purrwatch-ai-cam_bowls"
    assert cfg.feeding.zones == {"food": "suspected_eating", "water": "suspected_drinking"}
    assert cfg.feeding.enabled is False
    assert cfg.anomalies.zone_intrusion.enabled is False
    assert cfg.base_dir == CONFIG_DIR.parent
    assert cfg.resolve_path("weights/yolo11n.pt") == (CONFIG_DIR.parent / "weights" / "yolo11n.pt").resolve()


def test_load_p1_config_uses_behavior_a():
    cfg = load_config(CONFIG_DIR / "p1_cam_bowls.yaml")
    assert cfg.identity.enabled is False
    assert cfg.feeding.enabled is False
    assert cfg.anomalies.zone_intrusion.enabled is False


def test_load_cam_living():
    cfg = load_config(CONFIG_DIR / "cam_living.yaml")
    assert cfg.camera_id == "cam_living"
    assert cfg.source_type == "rtsp"
    assert cfg.feeding.enabled is False
    assert cfg.feeding.zones == {}
    assert cfg.anomalies.zone_intrusion.enabled is False
    assert "forbidden" in cfg.zones


def _base():
    return {
        "camera_id": "cam_test",
        "source": "assets/videos/x.mp4",
        "zones": {"food": [[0.1, 0.5], [0.4, 0.5], [0.4, 0.9], [0.1, 0.9]]},
        "model": {},
        "inference": {},
        "zone_rules": {},
        "feeding": {"enabled": False, "zones": {}},
        "identity": {},
        "anomalies": {"zone_intrusion": {"enabled": False, "zones": []}},
        "mqtt": {"topics": {"zone": "pet/ai/{camera_id}/zone", "event": "pet/ai/{camera_id}/event"}},
        "output": {},
    }


def test_defaults_applied():
    cfg = parse_config(_base())
    assert cfg.source_type == "file"
    assert cfg.realtime is True
    assert cfg.model.classes == [15]
    assert cfg.inference.infer_fps == 3.0
    assert cfg.mqtt.client_id == "purrwatch-ai-cam_test"
    assert cfg.identity.enabled is False
    assert cfg.feeding.enabled is False
    assert cfg.anomalies.zone_intrusion.enabled is False


@pytest.mark.parametrize(
    "mutate, keyword",
    [
        (lambda d: d.update({"camera_id": ""}), "camera_id"),
        (lambda d: d.update({"source_type": "http"}), "source_type"),
        (lambda d: d.update({"unknown_section": {}}), "未知顶层字段"),
        (lambda d: d["zones"].update({"kitchen": [[0.1, 0.1], [0.2, 0.1], [0.2, 0.2]]}), "区域名"),
        (lambda d: d["zones"].update({"food": [[0.1, 0.1], [0.2, 0.1]]}), "至少需要 3 个顶点"),
        (lambda d: d["zones"].update({"food": [[0.1, 0.1], [1.2, 0.1], [0.2, 0.2]]}), "0~1"),
        (lambda d: d["feeding"].update({"enabled": True, "zones": {"water": "suspected_drinking"}}), "未定义的区域"),
        (lambda d: d["feeding"].update({"zones": {"food": "eating"}}), "suspected_eating"),
        (lambda d: d["model"].update({"conf": 0}), "model.conf"),
        (lambda d: d["inference"].update({"infer_fps": 0}), "infer_fps"),
        (lambda d: d["zone_rules"].update({"anchor": "top"}), "anchor"),
        (lambda d: d["mqtt"].update({"qos": 5}), "mqtt.qos"),
        (lambda d: d["mqtt"]["topics"].update({"zone": "pet/ai/zone"}), "camera_id"),
        (lambda d: d["anomalies"]["zone_intrusion"].update({"zones": ["kitchen"]}), "未定义的区域"),
        (lambda d: d["identity"].update({"model": "osnet_x0_25"}), "identity.model"),
    ],
)
def test_invalid_configs(mutate, keyword):
    data = _base()
    mutate(data)
    with pytest.raises(ConfigError) as exc:
        parse_config(data)
    assert keyword in str(exc.value)


def test_load_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="不存在"):
        load_config(tmp_path / "nope.yaml")
