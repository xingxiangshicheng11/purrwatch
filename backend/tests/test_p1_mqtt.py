"""Real local MQTT broker integration (optional test dependency amqtt)."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models import ActivityRecord, Event
from tests.helpers import authenticate_demo

BROKER = """
import asyncio, sys
from amqtt.broker import Broker
async def main():
    b=Broker({"listeners":{"default":{"type":"tcp","bind":"127.0.0.1:"+sys.argv[1]}},
              "plugins":{"amqtt.plugins.authentication.AnonymousAuthPlugin":{"allow_anonymous":True}}})
    await b.start()
    await asyncio.Event().wait()
asyncio.run(main())
"""
EDGE = """
import sys,time
from app.config import parse_config
from app.publisher import Publisher
from app.edge_adapter import EdgeAdapter
from app.zones import Observation
cfg=parse_config({"camera_id":"cam_bowls","source":"fake.mp4","source_type":"file",
"zones":{"food":[[.1,.1],[.5,.1],[.5,.5],[.1,.5]]},"zone_rules":{"enter_confirm_s":0,"leave_grace_s":0},
"anomalies":{"zone_intrusion":{"enabled":False,"zones":[]}},"feeding":{"enabled":True,"min_dwell_s":.1,"zones":{"food":"suspected_eating"}},
"mqtt":{"enabled":True,"host":"127.0.0.1","port":int(sys.argv[1]),"client_id":"p1-probe"}})
p=Publisher(cfg)
a=EdgeAdapter(cfg,p)
deadline=time.monotonic()+8
while p.roi._version<0 and time.monotonic()<deadline:
    time.sleep(.05)
assert p.roi._version>=0, "ROI retained message missing"
t=int(time.time()*1000)
a.process(t,[Observation(1,(20,20,30,30),.9)],100,100)
time.sleep(.3)
a.process(int(time.time()*1000),[Observation(1,(20,20,30,30),.9)],100,100)
time.sleep(.3)
a.process(int(time.time()*1000),[],100,100)
a.finish()
p.close()
assert a.event_types.get("suspected_eating")==1
"""


def test_real_mqtt_roi_tracking_and_event(monkeypatch):
    pytest.importorskip("amqtt")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    broker = subprocess.Popen(
        [sys.executable, "-c", BROKER, str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        deadline = time.monotonic() + 8
        while True:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    pass
                break
            except OSError:
                if time.monotonic() > deadline:
                    pytest.fail("Local MQTT broker failed to start")
                time.sleep(0.1)
        monkeypatch.setattr(settings, "mqtt_enabled", True)
        monkeypatch.setattr(settings, "mqtt_host", "127.0.0.1")
        monkeypatch.setattr(settings, "mqtt_port", port)
        start = int(time.time() * 1000)
        with TestClient(app) as client:
            authenticate_demo(client)
            with SessionLocal() as db:
                baseline_events = {event.id for event in db.query(Event).filter(Event.camera_id == "cam_bowls").all()}
                baseline_records = {
                    record.id
                    for record in db.query(ActivityRecord).filter(ActivityRecord.camera_id == "cam_bowls").all()
                }
            # Existing DB camera. Save first, then late subscriber must receive retained ROI.
            time.sleep(1)
            res = client.put(
                "/api/settings/roi",
                json={"camera_id": "cam_bowls", "zones": {"food": [0.1, 0.1, 0.4, 0.4], "water": [], "forbidden": []}},
            )
            assert res.status_code == 200, res.text
            ai_dir = Path(__file__).resolve().parents[2] / "ai-service"
            result = subprocess.run(
                [sys.executable, "-c", EDGE, str(port)],
                cwd=ai_dir,
                env={**os.environ, "PYTHONPATH": str(ai_dir)},
                capture_output=True,
                text=True,
                timeout=15,
            )
            assert result.returncode == 0, result.stdout + result.stderr
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                with SessionLocal() as db:
                    events = [
                        event
                        for event in db.query(Event)
                        .filter(
                            Event.camera_id == "cam_bowls",
                            Event.created_ts_ms >= start,
                            Event.event_type == "suspected_eating",
                        )
                        .all()
                        if event.id not in baseline_events
                    ]
                    records = [
                        record
                        for record in db.query(ActivityRecord)
                        .filter(ActivityRecord.camera_id == "cam_bowls", ActivityRecord.created_ts_ms >= start)
                        .all()
                        if record.id not in baseline_records
                    ]
                    if events and records and records[-1].leave_ts_ms:
                        assert len(events) == 1
                        assert events[0].cat_id is None and events[0].weight_change_g is None
                        break
                time.sleep(0.1)
            else:
                pytest.fail("MQTT event/activity not persisted")
            tracking = client.get("/api/cameras/cam_bowls/tracking")
            assert tracking.status_code == 200, tracking.text
            assert tracking.json()["detections"] == [] and not tracking.json()["stale"]
    finally:
        broker.terminate()
        broker.wait(timeout=5)
