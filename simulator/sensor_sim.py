import argparse
import json
import math
import os
import sys
import threading
import time
from dataclasses import dataclass

DEFAULT_TOPIC_PREFIX = "pet"
DEFAULT_FOCUS_INTERVAL = 0.2
DEFAULT_STATUS_INTERVAL = 10.0
DEFAULT_KEEPALIVE = 30
MAX_FOCUS_DURATION_S = 300.0


def _now_ms() -> int:
    return int(time.time() * 1000)


def _log(node_id: str, message: str) -> None:
    print(f"[sim {node_id}] {message}", flush=True)


def build_payload(
    node_id: str,
    food_g: float,
    water_g: float,
    temp_c: float,
    humidity: float,
    sampling_mode: str,
    smoke_mv: float | None = None,
    smoke_alarm: bool | None = None,
    smoke_only: bool = False,
    illuminance: float | None = None,
    pir_motion: bool | None = None,
    weights_only: bool = False,
) -> dict:
    payload = {
        "node_id": node_id,
        "ts_ms": _now_ms(),
        "sampling_mode": sampling_mode,
    }
    if not smoke_only:
        payload.update(
            {
                "food_g": round(food_g, 1),
                "water_g": round(water_g, 1),
            }
        )
        if not weights_only:
            payload.update(
                {
                    "temp_c": round(temp_c, 1),
                    "humidity": round(humidity, 1),
                }
            )
        # 光照 / PIR 是契约里的可选扩展字段（IA1/IS1 扩展板才有），默认不发，
        # 只有显式给值时带上，免得影响既有报文断言。
        if illuminance is not None:
            payload["illuminance"] = round(float(illuminance), 1)
        if pir_motion is not None:
            payload["pir_motion"] = bool(pir_motion)
    if smoke_mv is not None:
        payload["smoke_mv"] = round(float(smoke_mv), 1)
    if smoke_alarm is not None:
        payload["smoke_alarm"] = bool(smoke_alarm)
    return payload


def build_status_payload(node_id: str, online: bool) -> dict:
    return {
        "node_id": node_id,
        "ts_ms": _now_ms(),
        "online": bool(online),
    }


def topics_for(topic_prefix: str, node_id: str) -> dict:
    base = f"{topic_prefix}/sensor/{node_id}"
    return {
        "telemetry": f"{base}/telemetry",
        "status": f"{base}/status",
        "sampling_cmd": f"{base}/cmd/sampling",
        "weight_cmd": f"{base}/cmd/weight",
    }


def parse_sampling_command(raw: str | bytes, max_duration_s: float = MAX_FOCUS_DURATION_S) -> tuple[str, float]:
    """Parse a sampling command payload.

    Returns (mode, duration_s). duration_s is 0.0 for ``normal``.
    Raises ValueError for malformed commands so callers can log and ignore them.
    """
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("payload is not valid UTF-8") from exc
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("payload is not valid JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("payload must be a JSON object")

    mode = data.get("mode")
    if mode == "normal":
        return "normal", 0.0
    if mode != "focus":
        raise ValueError("mode must be 'normal' or 'focus'")

    duration = data.get("duration_s")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)):
        raise ValueError("focus requires a numeric duration_s")
    duration = float(duration)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("duration_s must be a positive finite number")
    return "focus", min(duration, max_duration_s)


def parse_weight_command(raw: str | bytes) -> tuple[float, float]:
    """Parse a simulated bowl weight delta command; return (food_delta_g, water_delta_g)."""
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("payload is not valid UTF-8") from exc
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("payload is not valid JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("payload must be a JSON object")
    deltas: list[float] = []
    for key in ("delta_food_g", "delta_water_g"):
        value = data.get(key, 0.0)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} must be a non-negative number")
        number = float(value)
        if not math.isfinite(number) or number < 0:
            raise ValueError(f"{key} must be a non-negative number")
        deltas.append(number)
    food_delta, water_delta = deltas
    if food_delta == 0.0 and water_delta == 0.0:
        raise ValueError("weight delta must be positive")
    return food_delta, water_delta


@dataclass(frozen=True)
class SamplingSnapshot:
    mode: str
    interval: float
    version: int


class SamplingController:
    """Tracks normal/focus mode and the automatic focus timeout."""

    def __init__(
        self, normal_interval: float = 1.0, focus_interval: float = DEFAULT_FOCUS_INTERVAL, clock=time.monotonic
    ):
        if normal_interval <= 0 or focus_interval <= 0:
            raise ValueError("sampling intervals must be positive")
        self.normal_interval = float(normal_interval)
        self.focus_interval = float(focus_interval)
        self._clock = clock
        self._mode = "normal"
        self._focus_until: float | None = None
        self._version = 0

    def _expire_if_needed(self, now: float) -> None:
        if self._focus_until is not None and now >= self._focus_until:
            self._mode = "normal"
            self._focus_until = None
            self._version += 1

    def apply_command(self, mode: str, duration_s: float = 0.0, now: float | None = None) -> None:
        now = self._clock() if now is None else now
        self._expire_if_needed(now)
        if mode == "focus":
            if not math.isfinite(duration_s) or duration_s <= 0:
                raise ValueError("focus duration must be a positive finite number")
            self._mode = "focus"
            self._focus_until = now + float(duration_s)
        elif mode == "normal":
            self._mode = "normal"
            self._focus_until = None
        else:
            raise ValueError("mode must be 'normal' or 'focus'")
        self._version += 1

    def snapshot(self, now: float | None = None) -> SamplingSnapshot:
        now = self._clock() if now is None else now
        self._expire_if_needed(now)
        interval = self.focus_interval if self._mode == "focus" else self.normal_interval
        return SamplingSnapshot(mode=self._mode, interval=interval, version=self._version)


class TelemetryState:
    """Simple simulated weight/environment values that drift with elapsed time."""

    def __init__(
        self,
        food_g: float = 380.0,
        water_g: float = 1250.0,
        temp_c: float = 24.5,
        humidity: float = 52.0,
        food_rate_g_per_s: float = 1.5,
        water_rate_g_per_s: float = 2.0,
        temp_rate_c_per_s: float = 0.1,
        humidity_rate_per_s: float = 0.2,
    ):
        self.food_g = food_g
        self.water_g = water_g
        self.temp_c = temp_c
        self.humidity = humidity
        self.food_rate_g_per_s = food_rate_g_per_s
        self.water_rate_g_per_s = water_rate_g_per_s
        self.temp_rate_c_per_s = temp_rate_c_per_s
        self.humidity_rate_per_s = humidity_rate_per_s

    def advance(self, dt: float) -> None:
        if dt <= 0:
            return
        self.food_g = max(0.0, self.food_g - self.food_rate_g_per_s * dt)
        self.water_g = max(0.0, self.water_g - self.water_rate_g_per_s * dt)
        self.temp_c += self.temp_rate_c_per_s * dt
        self.humidity = min(100.0, self.humidity + self.humidity_rate_per_s * dt)

    def apply_delta(self, food_delta_g: float = 0.0, water_delta_g: float = 0.0) -> None:
        if food_delta_g:
            self.food_g = max(0.0, self.food_g + food_delta_g)
        if water_delta_g:
            self.water_g = max(0.0, self.water_g + water_delta_g)


def run_dry(
    node_id: str,
    count: int,
    interval: float,
    smoke_mv: float | None = None,
    smoke_alarm: bool | None = None,
    smoke_only: bool = False,
    illuminance: float | None = None,
    pir_motion: bool | None = None,
    *,
    food_g: float = 380.0,
    water_g: float = 1250.0,
    temp_c: float = 24.5,
    humidity: float = 52.0,
    food_rate_g_per_s: float = 1.5,
    water_rate_g_per_s: float = 2.0,
    temp_rate_c_per_s: float = 0.1,
    humidity_rate_per_s: float = 0.2,
    weights_only: bool = False,
) -> None:
    state = TelemetryState(
        food_g=food_g,
        water_g=water_g,
        temp_c=temp_c,
        humidity=humidity,
        food_rate_g_per_s=food_rate_g_per_s,
        water_rate_g_per_s=water_rate_g_per_s,
        temp_rate_c_per_s=temp_rate_c_per_s,
        humidity_rate_per_s=humidity_rate_per_s,
    )
    for i in range(count):
        payload = build_payload(
            node_id,
            state.food_g,
            state.water_g,
            state.temp_c,
            state.humidity,
            "normal",
            smoke_mv=smoke_mv,
            smoke_alarm=smoke_alarm,
            smoke_only=smoke_only,
            illuminance=illuminance,
            pir_motion=pir_motion,
            weights_only=weights_only,
        )
        print(json.dumps(payload, ensure_ascii=False))
        state.advance(interval)
        if i < count - 1 and interval > 0:
            time.sleep(interval)


def run_mqtt(
    host: str,
    port: int,
    node_id: str,
    count: int = 0,
    interval: float = 1.0,
    topic_prefix: str = DEFAULT_TOPIC_PREFIX,
    *,
    focus_interval: float = DEFAULT_FOCUS_INTERVAL,
    status_interval: float = DEFAULT_STATUS_INTERVAL,
    keepalive: int = DEFAULT_KEEPALIVE,
    run_seconds: float = 0.0,
    simulate_crash_after: int = 0,
    max_focus_duration_s: float = MAX_FOCUS_DURATION_S,
    smoke_mv: float | None = None,
    smoke_alarm: bool | None = None,
    smoke_only: bool = False,
    illuminance: float | None = None,
    pir_motion: bool | None = None,
    weights_only: bool = False,
    food_g: float = 380.0,
    water_g: float = 1250.0,
    temp_c: float = 24.5,
    humidity: float = 52.0,
    food_rate_g_per_s: float = 1.5,
    water_rate_g_per_s: float = 2.0,
    temp_rate_c_per_s: float = 0.1,
    humidity_rate_per_s: float = 0.2,
) -> None:
    """Run one simulated sensor node against an MQTT broker.

    ``count == 0`` publishes until interrupted (or ``run_seconds`` elapses).
    """
    import paho.mqtt.client as mqtt

    if interval <= 0 or focus_interval <= 0:
        raise ValueError("sampling intervals must be positive")
    if status_interval <= 0:
        raise ValueError("status-interval must be positive")
    if not 1 <= keepalive <= 65535:
        raise ValueError("keepalive must be between 1 and 65535 seconds")

    topics = topics_for(topic_prefix, node_id)
    sampling = SamplingController(normal_interval=interval, focus_interval=focus_interval)
    state = TelemetryState(
        food_g=food_g,
        water_g=water_g,
        temp_c=temp_c,
        humidity=humidity,
        food_rate_g_per_s=food_rate_g_per_s,
        water_rate_g_per_s=water_rate_g_per_s,
        temp_rate_c_per_s=temp_rate_c_per_s,
        humidity_rate_per_s=humidity_rate_per_s,
    )
    connected = threading.Event()
    stopped = threading.Event()
    connect_errors: list[str] = []
    delta_lock = threading.Lock()
    pending_food_delta = 0.0
    pending_water_delta = 0.0

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"sim-{node_id}-{os.getpid()}",
    )
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.will_set(
        topics["status"],
        json.dumps(build_status_payload(node_id, False), ensure_ascii=False),
        qos=1,
        retain=True,
    )

    def on_connect(client, userdata, flags, reason_code, properties):
        if getattr(reason_code, "is_failure", False):
            connect_errors.append(str(reason_code))
            _log(node_id, f"broker rejected connection: {reason_code}")
            return
        connected.set()
        client.publish(
            topics["status"],
            json.dumps(build_status_payload(node_id, True), ensure_ascii=False),
            qos=1,
            retain=True,
        )
        client.subscribe(topics["sampling_cmd"], qos=1)
        client.subscribe(topics["weight_cmd"], qos=1)
        _log(node_id, f"connected to {host}:{port}; online; subscribed {topics['sampling_cmd']}")
        _log(node_id, f"subscribed {topics['weight_cmd']}")

    def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
        connected.clear()
        if not stopped.is_set() and reason_code != 0:
            _log(node_id, f"disconnected ({reason_code}); reconnecting")

    def on_message(client, userdata, message):
        nonlocal pending_food_delta, pending_water_delta
        if message.topic == topics["weight_cmd"]:
            try:
                food_delta, water_delta = parse_weight_command(message.payload)
            except ValueError as exc:
                _log(node_id, f"ignored weight command: {exc}")
                return
            with delta_lock:
                pending_food_delta += food_delta
                pending_water_delta += water_delta
            _log(node_id, f"weight command: food +{food_delta:.1f} g, water +{water_delta:.1f} g")
            return
        if message.topic != topics["sampling_cmd"]:
            return
        try:
            command = json.loads(message.payload.decode("utf-8"))
            mode, duration_s = parse_sampling_command(message.payload, max_focus_duration_s)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            _log(node_id, f"ignored sampling command: {exc}")
            return
        now = time.monotonic()
        sampling.apply_command(mode, duration_s, now=now)
        if mode == "focus":
            requested = command.get("duration_s") if isinstance(command, dict) else None
            suffix = "" if requested == duration_s else f" (requested {requested}s, clamped to {duration_s:g}s)"
            _log(node_id, f"focus mode for {duration_s:g}s{suffix}")
        else:
            _log(node_id, "normal mode requested")

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message

    def publish_offline() -> None:
        if not client.is_connected():
            return
        info = client.publish(
            topics["status"],
            json.dumps(build_status_payload(node_id, False), ensure_ascii=False),
            qos=1,
            retain=True,
        )
        try:
            info.wait_for_publish(timeout=2.0)
        except (RuntimeError, ValueError, TypeError):
            pass

    client.connect(host, port, keepalive=keepalive)
    client.loop_start()
    try:
        if not connected.wait(timeout=5.0):
            detail = connect_errors[0] if connect_errors else "no CONNACK received"
            raise RuntimeError(f"could not connect to MQTT broker at {host}:{port}: {detail}")

        started_at = time.monotonic()
        run_deadline = started_at + run_seconds if run_seconds and run_seconds > 0 else None
        next_telemetry = started_at
        next_status = started_at + status_interval
        last_publish: float | None = None
        last_version = sampling.snapshot(started_at).version
        sent = 0

        while not stopped.is_set():
            now = time.monotonic()
            if run_deadline is not None and now >= run_deadline:
                break
            if count and sent >= count:
                break
            if simulate_crash_after and sent >= simulate_crash_after:
                _log(node_id, f"simulating abrupt crash after {sent} telemetry messages (LWT test)")
                os._exit(1)

            snapshot = sampling.snapshot(now)
            if snapshot.version != last_version:
                if snapshot.mode == "focus":
                    next_telemetry = min(next_telemetry, now)
                last_version = snapshot.version

            if connected.is_set() and now >= next_status:
                client.publish(
                    topics["status"],
                    json.dumps(build_status_payload(node_id, True), ensure_ascii=False),
                    qos=1,
                    retain=True,
                )
                next_status = now + status_interval

            if now >= next_telemetry:
                if connected.is_set():
                    dt = 0.0 if last_publish is None else min(now - last_publish, 5.0)
                    with delta_lock:
                        food_delta = pending_food_delta
                        water_delta = pending_water_delta
                        pending_food_delta = 0.0
                        pending_water_delta = 0.0
                    state.apply_delta(food_delta, water_delta)
                    state.advance(dt)
                    payload = build_payload(
                        node_id,
                        state.food_g,
                        state.water_g,
                        state.temp_c,
                        state.humidity,
                        snapshot.mode,
                        smoke_mv=smoke_mv,
                        smoke_alarm=smoke_alarm,
                        smoke_only=smoke_only,
                        illuminance=illuminance,
                        pir_motion=pir_motion,
                        weights_only=weights_only,
                    )
                    client.publish(
                        topics["telemetry"],
                        json.dumps(payload, ensure_ascii=False),
                        qos=0,
                    )
                    sent += 1
                    last_publish = now
                next_telemetry = now + sampling.snapshot(now).interval

            if simulate_crash_after and sent >= simulate_crash_after:
                _log(node_id, f"simulating abrupt crash after {sent} telemetry messages (LWT test)")
                os._exit(1)

            time.sleep(0.02)
    except KeyboardInterrupt:
        _log(node_id, "interrupted; going offline")
    finally:
        stopped.set()
        publish_offline()
        try:
            client.disconnect()
        except Exception:
            pass
        client.loop_stop()


def _positive_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be a positive number")
    return number


def _non_negative_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("must be zero or a positive number")
    return number


def _non_negative_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or a positive integer")
    return number


def main() -> None:
    parser = argparse.ArgumentParser(description="PurrWatch sensor telemetry simulator")
    parser.add_argument("--node-id", default="bowls-01")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--topic-prefix", default=DEFAULT_TOPIC_PREFIX)
    parser.add_argument("--interval", type=_positive_float, default=1.0, help="normal sampling period in seconds")
    parser.add_argument(
        "--focus-interval",
        type=_positive_float,
        default=DEFAULT_FOCUS_INTERVAL,
        help="focus sampling period in seconds",
    )
    parser.add_argument(
        "--status-interval", type=_positive_float, default=DEFAULT_STATUS_INTERVAL, help="heartbeat period in seconds"
    )
    parser.add_argument("--keepalive", type=int, default=DEFAULT_KEEPALIVE, help="MQTT keepalive in seconds")
    parser.add_argument(
        "--food-g", type=_non_negative_float, default=380.0, help="initial simulated food weight in grams"
    )
    parser.add_argument(
        "--water-g", type=_non_negative_float, default=1250.0, help="initial simulated water weight in grams"
    )
    parser.add_argument(
        "--temp-c", type=_non_negative_float, default=24.5, help="initial simulated temperature in Celsius"
    )
    parser.add_argument(
        "--humidity", type=_non_negative_float, default=52.0, help="initial simulated humidity in percent"
    )
    parser.add_argument(
        "--food-rate", type=_non_negative_float, default=1.5, help="simulated food decrease in grams per second"
    )
    parser.add_argument(
        "--water-rate", type=_non_negative_float, default=2.0, help="simulated water decrease in grams per second"
    )
    parser.add_argument(
        "--temp-rate", type=_non_negative_float, default=0.1, help="simulated temperature drift in Celsius per second"
    )
    parser.add_argument(
        "--humidity-rate", type=_non_negative_float, default=0.2, help="simulated humidity drift in percent per second"
    )
    parser.add_argument(
        "--run-seconds",
        type=_non_negative_float,
        default=0.0,
        help="stop cleanly after this many seconds (0 = no limit)",
    )
    parser.add_argument(
        "--simulate-crash-after",
        type=_non_negative_int,
        default=0,
        help="abruptly exit after N telemetry messages to test LWT (0 = off)",
    )
    parser.add_argument(
        "--max-focus-duration",
        type=_positive_float,
        default=MAX_FOCUS_DURATION_S,
        help="upper bound applied to focus duration_s",
    )
    parser.add_argument(
        "--count",
        type=_non_negative_int,
        default=0,
        help="number of telemetry messages; 0 means unlimited (or 1 in --dry-run)",
    )
    parser.add_argument(
        "--smoke-mv",
        type=_non_negative_float,
        default=None,
        help="optional MQ-2 ADC voltage reading in mV for a smoke sensor node",
    )
    parser.add_argument(
        "--smoke-alarm",
        action="store_true",
        help="optional device-side smoke alarm flag for a smoke sensor node",
    )
    simulation_mode = parser.add_mutually_exclusive_group()
    simulation_mode.add_argument(
        "--smoke-only",
        action="store_true",
        help="only publish node_id/ts_ms/sampling_mode and optional smoke fields",
    )
    simulation_mode.add_argument(
        "--weights-only",
        action="store_true",
        help="only publish node_id/ts_ms/sampling_mode and food_g/water_g (omit temp_c/humidity)",
    )
    parser.add_argument(
        "--illuminance",
        type=_non_negative_float,
        default=None,
        help="optional illuminance (lux) from an IA1/IS1 expansion board",
    )
    parser.add_argument(
        "--pir-motion",
        type=_non_negative_int,
        default=None,
        choices=(0, 1),
        help="optional PIR motion flag (0/1) from an IA1/IS1 expansion board",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not 1 <= args.keepalive <= 65535:
        parser.error("--keepalive must be between 1 and 65535")

    smoke_alarm = True if args.smoke_alarm else None
    pir_motion = None if args.pir_motion is None else bool(args.pir_motion)
    if args.dry_run:
        run_dry(
            args.node_id,
            args.count if args.count > 0 else 1,
            args.interval,
            smoke_mv=args.smoke_mv,
            smoke_alarm=smoke_alarm,
            smoke_only=args.smoke_only,
            illuminance=args.illuminance,
            pir_motion=pir_motion,
            food_g=args.food_g,
            water_g=args.water_g,
            temp_c=args.temp_c,
            humidity=args.humidity,
            food_rate_g_per_s=args.food_rate,
            water_rate_g_per_s=args.water_rate,
            temp_rate_c_per_s=args.temp_rate,
            humidity_rate_per_s=args.humidity_rate,
            weights_only=args.weights_only,
        )
        return

    try:
        run_mqtt(
            args.host,
            args.port,
            args.node_id,
            args.count,
            args.interval,
            args.topic_prefix,
            focus_interval=args.focus_interval,
            status_interval=args.status_interval,
            keepalive=args.keepalive,
            run_seconds=args.run_seconds,
            simulate_crash_after=args.simulate_crash_after,
            max_focus_duration_s=args.max_focus_duration,
            smoke_mv=args.smoke_mv,
            smoke_alarm=smoke_alarm,
            smoke_only=args.smoke_only,
            illuminance=args.illuminance,
            pir_motion=pir_motion,
            food_g=args.food_g,
            water_g=args.water_g,
            temp_c=args.temp_c,
            humidity=args.humidity,
            food_rate_g_per_s=args.food_rate,
            water_rate_g_per_s=args.water_rate,
            temp_rate_c_per_s=args.temp_rate,
            humidity_rate_per_s=args.humidity_rate,
            weights_only=args.weights_only,
        )
    except Exception as exc:
        print(json.dumps({"error": str(exc), "hint": "start Mosquitto or use --dry-run"}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
