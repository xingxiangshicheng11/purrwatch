"""camera_heartbeat.py 纯函数与循环逻辑测试。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import camera_heartbeat as hb


def test_build_heartbeat_payload() -> None:
    payload = hb.build_heartbeat_payload(now_ms=123456, online=True)
    assert payload == {"online": True, "ts_ms": 123456}
    offline = hb.build_heartbeat_payload(now_ms=123456, online=False)
    assert offline == {"online": False, "ts_ms": 123456}


def test_heartbeat_once_calls_camera_endpoint(monkeypatch) -> None:
    calls: list[tuple[str, str, dict, str | None]] = []

    def fake_request(method, url, payload, token=None, timeout=5.0):
        calls.append((method, url, payload, token))
        return 200, {"id": "cam_bowls", "status": "online"}

    monkeypatch.setattr(hb, "_request_json", fake_request)
    status, body = hb.heartbeat_once(
        "http://127.0.0.1:8000/",
        "cam_bowls",
        "tok-123",
        timeout=3.0,
        now_ms=999,
    )
    assert status == 200
    assert body["status"] == "online"
    assert len(calls) == 1
    method, url, payload, token = calls[0]
    assert method == "POST"
    assert url == "http://127.0.0.1:8000/api/cameras/cam_bowls/heartbeat"
    assert payload == {"online": True, "ts_ms": 999}
    assert token == "tok-123"


def test_heartbeat_once_quotes_camera_id(monkeypatch) -> None:
    urls: list[str] = []

    def fake_request(method, url, payload, token=None, timeout=5.0):
        urls.append(url)
        return 200, {}

    monkeypatch.setattr(hb, "_request_json", fake_request)
    hb.heartbeat_once("http://127.0.0.1:8000", "cam bowls/1", "tok")
    assert urls == ["http://127.0.0.1:8000/api/cameras/cam%20bowls%2F1/heartbeat"]


def test_run_heartbeat_loop_count_and_sleep(monkeypatch) -> None:
    beats: list[str] = []
    sleeps: list[float] = []

    def fake_once(api_base, camera_id, token, timeout=5.0, now_ms=None, online=True):
        beats.append(camera_id)
        return 200, {"status": "online"}

    monkeypatch.setattr(hb, "heartbeat_once", fake_once)
    monkeypatch.setattr(hb.time, "sleep", lambda seconds: sleeps.append(seconds))
    code = hb.run_heartbeat_loop(
        "http://127.0.0.1:8000",
        "cam_bowls",
        "tok",
        interval=2.5,
        count=2,
        timeout=1.0,
    )
    assert code == 0
    assert beats == ["cam_bowls", "cam_bowls"]
    assert sleeps == [2.5]


def test_run_heartbeat_loop_single_error_returns_nonzero(monkeypatch) -> None:
    def fake_once(*args, **kwargs):
        raise OSError("backend down")

    monkeypatch.setattr(hb, "heartbeat_once", fake_once)
    assert hb.run_heartbeat_loop("http://127.0.0.1:8000", "cam_bowls", "tok", count=1) == 1


def test_main_requires_token() -> None:
    assert hb.main(["--camera-id", "cam_bowls", "--token", "", "--once"]) == 1
