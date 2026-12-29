from datetime import datetime, timedelta, timezone

BEIJING_TZ = timezone(timedelta(hours=8))


def beijing_datetime(ts_ms: int) -> datetime:
    return datetime.fromtimestamp(ts_ms / 1000, BEIJING_TZ)


def beijing_day_bounds_ms(now_ms: int) -> tuple[int, int]:
    dt = beijing_datetime(now_ms)
    start = dt.replace(hour=0, minute=0, second=0, microsecond=0)
    return int(start.timestamp() * 1000), int((start + timedelta(days=1)).timestamp() * 1000)


def beijing_date_bounds_ms(value: str) -> tuple[int, int]:
    day = datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=BEIJING_TZ)
    start = int(day.timestamp() * 1000)
    return start, start + 24 * 3600 * 1000


def _parse_hhmm(value: str) -> int | None:
    try:
        hour_text, minute_text = value.strip().split(":", 1)
        hour = int(hour_text)
        minute = int(minute_text)
    except (AttributeError, ValueError):
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour * 60 + minute


def within_beijing_time_range(now_ms: int, time_range: object) -> bool:
    if not isinstance(time_range, (list, tuple)) or len(time_range) != 2:
        return False
    start = _parse_hhmm(time_range[0])
    end = _parse_hhmm(time_range[1])
    if start is None or end is None:
        return False
    current = beijing_datetime(now_ms)
    current_minutes = current.hour * 60 + current.minute
    if start <= end:
        return start <= current_minutes < end
    return current_minutes >= start or current_minutes < end
