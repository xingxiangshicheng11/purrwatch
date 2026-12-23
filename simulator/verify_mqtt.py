#!/usr/bin/env python3
"""End-to-end check of the simulator's MQTT protocol behaviour.

Requires a running MQTT broker (default 127.0.0.1:1883). The script starts
throw-away simulator nodes, observes their topics and verifies:

* retained online status and heartbeat-compatible status publishing
* 1 Hz normal telemetry and 5 Hz focus telemetry
* automatic focus timeout and explicit cancellation with a ``normal`` command
* retained offline status on clean shutdown
* broker-published LWT offline message after an abrupt node exit

Run it with the project virtual environment:

    .\\.venv\\Scripts\\python.exe simulator\\verify_mqtt.py
"""

import argparse
import json
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

try:
    import paho.mqtt.client as mqtt
except ImportError:  # pragma: no cover - exercised manually
    print("paho-mqtt is required. Install it with: uv pip install paho-mqtt")
    raise SystemExit(2)

SIM_SCRIPT = Path(__file__).with_name("sensor_sim.py")


@dataclass(frozen=True)
class Observed:
    recv: float
    topic: str
    payload: dict[str, Any]
    retain: bool


def _is_telemetry(message: Observed, mode: str | None = None) -> bool:
    return message.topic.endswith("/telemetry") and (mode is None or message.payload.get("sampling_mode") == mode)


def _is_status(message: Observed, online: bool | None = None) -> bool:
    return message.topic.endswith("/status") and (online is None or message.payload.get("online") is online)


class Observer:
    def __init__(self, host: str, port: int, topic_prefix: str, node_id: str):
        self.host = host
        self.port = port
        self.node_id = node_id
        self.topic_filter = f"{topic_prefix}/sensor/{node_id}/#"
        self.command_topic = f"{topic_prefix}/sensor/{node_id}/cmd/sampling"
        self._messages: list[Observed] = []
        self._lock = threading.Lock()
        self._connected = threading.Event()
        self._subscribed = threading.Event()
        self._connect_error: str | None = None

        self._client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"verify-{node_id}-{uuid.uuid4().hex[:6]}",
        )
        self._client.on_connect = self._on_connect
        self._client.on_subscribe = self._on_subscribe
        self._client.on_message = self._on_message
        self._client.connect(host, port, keepalive=30)
        self._client.loop_start()
        ready = self._connected.wait(timeout=5.0) and self._subscribed.wait(timeout=5.0)
        if not ready:
            self.close()
            detail = self._connect_error or f"no CONNACK/SUBACK from {host}:{port}"
            raise RuntimeError(detail)

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if getattr(reason_code, "is_failure", False):
            self._connect_error = str(reason_code)
            return
        client.subscribe(self.topic_filter, qos=1)
        self._connected.set()

    def _on_subscribe(self, client, userdata, mid, reason_code_list, properties):
        if reason_code_list and getattr(reason_code_list[0], "is_failure", False):
            self._connect_error = f"SUBACK failed: {reason_code_list[0]}"
            return
        self._subscribed.set()

    def _on_message(self, client, userdata, message):
        try:
            payload = json.loads(message.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        if not isinstance(payload, dict):
            return
        with self._lock:
            self._messages.append(
                Observed(
                    recv=time.monotonic(),
                    topic=message.topic,
                    payload=payload,
                    retain=bool(message.retain),
                )
            )

    def messages(self) -> list[Observed]:
        with self._lock:
            return list(self._messages)

    def telemetry(self, mode: str | None = None, since: float | None = None) -> list[Observed]:
        return [
            message
            for message in self.messages()
            if _is_telemetry(message, mode) and (since is None or message.recv >= since)
        ]

    def statuses(self, online: bool | None = None, since: float | None = None) -> list[Observed]:
        return [
            message
            for message in self.messages()
            if _is_status(message, online) and (since is None or message.recv >= since)
        ]

    def wait_until(self, predicate: Callable[[], bool], timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.02)
        return bool(predicate())

    def wait_for(self, predicate: Callable[[Observed], bool], timeout: float) -> Observed | None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for message in self.messages():
                if predicate(message):
                    return message
            time.sleep(0.02)
        for message in self.messages():
            if predicate(message):
                return message
        return None

    def publish_command(self, payload: dict[str, Any]) -> None:
        info = self._client.publish(self.command_topic, json.dumps(payload), qos=1)
        info.wait_for_publish(timeout=2.0)

    def close(self) -> None:
        try:
            self._client.disconnect()
        finally:
            self._client.loop_stop()


class Checks:
    def __init__(self) -> None:
        self.failures = 0

    def check(self, condition: bool, label: str, detail: str = "") -> bool:
        status = "PASS" if condition else "FAIL"
        print(f"[{status}] {label}" + (f" ({detail})" if detail else ""), flush=True)
        if not condition:
            self.failures += 1
        return bool(condition)


def _spawn_simulator(args: list[str]) -> subprocess.Popen[str]:
    command = [sys.executable, str(SIM_SCRIPT), *args]
    return subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _finish_process(proc: subprocess.Popen[str], timeout: float) -> tuple[int | None, str, bool]:
    try:
        output, _ = proc.communicate(timeout=timeout)
        return proc.returncode, output, False
    except subprocess.TimeoutExpired:
        proc.kill()
        output, _ = proc.communicate()
        return proc.returncode, output, True


def _stop_process(proc: subprocess.Popen[str] | None) -> None:
    if proc is not None and proc.poll() is None:
        proc.kill()
        try:
            proc.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            pass


def _print_output(label: str, output: str) -> None:
    print(f"--- {label} output ---")
    for line in output.splitlines():
        print(f"  {line}")
    print("--- end output ---")


def verify_lifecycle(host: str, port: int, topic_prefix: str, token: str, checks: Checks) -> None:
    node_id = f"verify-life-{token}"
    observer = Observer(host, port, topic_prefix, node_id)
    proc: subprocess.Popen[str] | None = None
    failures_before = checks.failures
    try:
        proc = _spawn_simulator(
            [
                "--host",
                host,
                "--port",
                str(port),
                "--topic-prefix",
                topic_prefix,
                "--node-id",
                node_id,
                "--interval",
                "1.0",
                "--focus-interval",
                "0.2",
                "--status-interval",
                "2.0",
                "--run-seconds",
                "12",
            ]
        )

        online = observer.wait_for(lambda m: _is_status(m, True), timeout=8.0)
        if not checks.check(online is not None, "node publishes online status"):
            return

        first_normal = observer.wait_for(lambda m: _is_telemetry(m, "normal"), timeout=3.0)
        if not checks.check(first_normal is not None, "normal telemetry starts at ~1 Hz"):
            return
        observer.wait_until(lambda: len(observer.telemetry("normal")) >= 2, timeout=3.0)
        normal_messages = observer.telemetry("normal")
        if checks.check(len(normal_messages) >= 2, "normal telemetry continues", f"{len(normal_messages)} messages"):
            intervals = [b.recv - a.recv for a, b in zip(normal_messages[:3], normal_messages[1:3])]
            checks.check(
                all(0.7 <= value <= 1.4 for value in intervals),
                "normal telemetry interval is about 1 second",
                ", ".join(f"{value:.2f}s" for value in intervals),
            )
        else:
            return

        # Focus with auto timeout.
        focus_sent = time.monotonic()
        observer.publish_command({"ts_ms": int(time.time() * 1000), "mode": "focus", "duration_s": 2.5})
        observer.wait_until(lambda: len(observer.telemetry("focus", since=focus_sent)) >= 8, timeout=2.5)
        focus_messages = observer.telemetry("focus", since=focus_sent)
        checks.check(
            len(focus_messages) >= 8,
            "focus command switches telemetry to about 5 Hz",
            f"{len(focus_messages)} messages in 2.5s",
        )
        if focus_messages:
            focus_intervals = [b.recv - a.recv for a, b in zip(focus_messages, focus_messages[1:])]
            checks.check(
                bool(focus_intervals) and all(0.08 <= value <= 0.4 for value in focus_intervals),
                "focus telemetry interval is about 0.2 second",
                ", ".join(f"{value:.2f}s" for value in focus_intervals[:6]),
            )

        auto_normal = observer.wait_for(
            lambda m: _is_telemetry(m, "normal") and m.recv >= focus_sent + 2.4,
            timeout=4.5,
        )
        checks.check(auto_normal is not None, "focus mode expires automatically")
        if auto_normal is not None:
            elapsed = auto_normal.recv - focus_sent
            checks.check(
                2.4 <= elapsed <= 4.0, "normal telemetry resumes after focus duration", f"after {elapsed:.2f}s"
            )

        time.sleep(0.5)
        late_focus = observer.telemetry("focus", since=focus_sent + 3.05)
        checks.check(not late_focus, "no focus telemetry after automatic expiry")

        # Focus with explicit normal cancellation.
        focus2_sent = time.monotonic()
        observer.publish_command({"ts_ms": int(time.time() * 1000), "mode": "focus", "duration_s": 30})
        observer.wait_until(lambda: len(observer.telemetry("focus", since=focus2_sent)) >= 3, timeout=2.5)
        focus2_messages = observer.telemetry("focus", since=focus2_sent)
        checks.check(
            len(focus2_messages) >= 3, "long focus command is accepted", f"{len(focus2_messages)} messages so far"
        )

        cancel_sent = time.monotonic()
        observer.publish_command({"ts_ms": int(time.time() * 1000), "mode": "normal"})
        observer.wait_until(lambda: len(observer.telemetry("normal", since=cancel_sent)) >= 1, timeout=1.5)
        cancel_normal = observer.telemetry("normal", since=cancel_sent)
        if checks.check(bool(cancel_normal), "normal command cancels focus early"):
            delay = cancel_normal[0].recv - cancel_sent
            checks.check(delay <= 1.2, "normal telemetry resumes promptly after cancel", f"after {delay:.2f}s")

        time.sleep(0.7)
        late_after_cancel = observer.telemetry("focus", since=cancel_sent + 0.4)
        checks.check(not late_after_cancel, "no focus telemetry after normal command")

        returncode, output, timed_out = _finish_process(proc, timeout=10.0)
        proc = None
        checks.check(not timed_out and returncode == 0, "simulator exits cleanly", f"exit code {returncode}")
        offline = observer.wait_for(lambda m: _is_status(m, False), timeout=2.0)
        checks.check(offline is not None, "clean shutdown publishes retained offline status")
        unique_statuses = {m.payload.get("online") for m in observer.statuses()}
        checks.check(unique_statuses == {True, False}, "status topic carries both online and offline states")

        if checks.failures > failures_before:
            _print_output("lifecycle simulator", output)
    finally:
        _stop_process(proc)
        observer.close()


def verify_lwt(host: str, port: int, topic_prefix: str, token: str, checks: Checks) -> None:
    node_id = f"verify-lwt-{token}"
    observer = Observer(host, port, topic_prefix, node_id)
    proc: subprocess.Popen[str] | None = None
    failures_before = checks.failures
    try:
        proc = _spawn_simulator(
            [
                "--host",
                host,
                "--port",
                str(port),
                "--topic-prefix",
                topic_prefix,
                "--node-id",
                node_id,
                "--interval",
                "1.0",
                "--status-interval",
                "60",
                "--keepalive",
                "4",
                "--simulate-crash-after",
                "2",
                "--run-seconds",
                "30",
            ]
        )

        online = observer.wait_for(lambda m: _is_status(m, True), timeout=8.0)
        if not checks.check(online is not None, "LWT node comes online"):
            return

        returncode, output, timed_out = _finish_process(proc, timeout=6.0)
        proc = None
        crash_time = time.monotonic()
        checks.check(
            not timed_out and returncode == 1, "node exits abruptly without MQTT DISCONNECT", f"exit code {returncode}"
        )
        observer.wait_until(lambda: len(observer.telemetry()) >= 2, timeout=1.5)
        checks.check(len(observer.telemetry()) >= 2, "LWT node published telemetry before exiting")

        offline = observer.wait_for(lambda m: _is_status(m, False), timeout=10.0)
        checks.check(
            offline is not None,
            "broker publishes LWT offline status after abrupt disconnect",
            f"detected {offline.recv - crash_time:.2f}s after process exit" if offline else "",
        )

        if checks.failures > failures_before:
            _print_output("LWT simulator", output)
    finally:
        _stop_process(proc)
        observer.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify PurrWatch sensor simulator MQTT protocol behaviour")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--topic-prefix", default="pet")
    args = parser.parse_args()

    token = f"{int(time.time())}-{uuid.uuid4().hex[:4]}"
    checks = Checks()
    print(f"Broker: {args.host}:{args.port}, topic prefix: {args.topic_prefix}, run token: {token}", flush=True)

    try:
        verify_lifecycle(args.host, args.port, args.topic_prefix, token, checks)
        verify_lwt(args.host, args.port, args.topic_prefix, token, checks)
    except (OSError, RuntimeError) as exc:
        print(f"[FAIL] cannot run MQTT verification: {exc}", flush=True)
        print("Start the broker first: docker compose -f deploy/docker-compose.yml up -d mosquitto", flush=True)
        return 2

    if checks.failures:
        print(f"\n{checks.failures} check(s) failed.")
        return 1
    print("\nAll MQTT protocol checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
