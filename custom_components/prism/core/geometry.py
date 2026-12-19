"""Geometry helpers: polygon containment and sensor-local transforms."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any


def is_finite_number(value: Any) -> bool:
    """Return True for real, finite numbers (booleans are rejected)."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _xy(point: Any) -> tuple[float, float]:
    if isinstance(point, Mapping):
        return float(point["x"]), float(point["y"])
    return float(point[0]), float(point[1])


def point_in_polygon(point: Any, polygon: Sequence[Any]) -> bool:
    """Return whether point lies inside polygon using the ray-casting rule."""
    if polygon is None or len(polygon) < 3:
        return False
    px, py = _xy(point)

    inside = False
    count = len(polygon)
    j = count - 1

    for i in range(count):
        xi, yi = _xy(polygon[i])
        xj, yj = _xy(polygon[j])

        intersects = ((yi > py) != (yj > py)) and (
            px < (xj - xi) * (py - yi) / (yj - yi) + xi
        )
        if intersects:
            inside = not inside
        j = i

    return inside


def sensor_local_to_global(
    sensor_x: float,
    sensor_y: float,
    rotation_degrees: float,
    local_x: float,
    local_y: float,
) -> tuple[float, float]:
    """Convert sensor-local (left/right, forward) millimetres to room coordinates."""
    rad = math.radians(rotation_degrees)

    fx = math.sin(rad)
    fy = math.cos(rad)

    rx = math.cos(rad)
    ry = -math.sin(rad)

    room_x = sensor_x + local_x * rx + local_y * fx
    room_y = sensor_y + local_x * ry + local_y * fy
    return room_x, room_y


def point_distance(ax: float, ay: float, bx: float, by: float) -> float:
    """Euclidean distance between two points in millimetres."""
    return math.hypot(ax - bx, ay - by)


def find_containing_room(
    rooms: Mapping[str, Mapping[str, Any]], point: Any
) -> str:
    """Return the first containing room ID in deterministic (sorted) order."""
    for room_id in sorted(rooms):
        room = rooms[room_id]
        polygon = room.get("polygon") or []
        if point_in_polygon(point, polygon):
            return room_id
    return ""
