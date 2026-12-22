from typing import Iterable, Sequence


Point = tuple[float, float]
Rect = tuple[float, float, float, float]


def point_in_rect(point: Point, rect: Rect) -> bool:
    x, y = point
    left, top, width, height = rect
    return left <= x <= left + width and top <= y <= top + height


def bbox_bottom_center(bbox: Sequence[float]) -> Point:
    x1, y1, x2, y2 = bbox[:4]
    return ((x1 + x2) / 2.0, y2)


def zone_state(previous_inside: bool, inside: bool) -> str | None:
    if inside and not previous_inside:
        return "enter"
    if previous_inside and not inside:
        return "leave"
    return None


def labels_in_zone(centers: Iterable[Point], rect: Rect) -> list[Point]:
    return [center for center in centers if point_in_rect(center, rect)]
