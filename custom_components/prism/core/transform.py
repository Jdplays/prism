"""Radar target to observation transform."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from .geometry import find_containing_room, sensor_local_to_global
from .timeutil import now_iso

_INVALID_STRINGS = {"", "unknown", "unavailable", "none", "null"}


def parse_target_xy(
    x: Any, y: Any, distance: Any
) -> tuple[float, float] | None:
    """Return validated (raw_x, raw_y) or None for invalid/both-zero targets."""
    raw_x = parse_ha_float(x)
    raw_y: float | None = None
    if y is not None and str(y).strip() != "":
        raw_y = parse_ha_float(y)
    if raw_y is None and distance is not None and str(distance).strip() != "":
        raw_y = parse_ha_float(distance)
    if raw_x is None or raw_y is None:
        return None
    if raw_x == 0 and raw_y == 0:
        return None
    return raw_x, raw_y


def is_valid_target_values(x: Any, y: Any, distance: Any) -> bool:
    """Return True when x/y/distance represent a robot-usable radar target."""
    return parse_target_xy(x, y, distance) is not None


def parse_ha_float(value: Any) -> float | None:
    """Parse a Home Assistant state string into a finite float.

    Rejects empty strings, unknown/unavailable/none/null, non-numeric strings,
    NaN and infinities.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    if not isinstance(value, str):
        return None

    text = value.strip().lower()
    if text in _INVALID_STRINGS:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    return number


def transform_target_to_observation(
    rooms: Mapping[str, Mapping[str, Any]],
    source_room_id: str,
    sensor: Mapping[str, Any],
    target_id: int,
    x: Any,
    y: Any,
    distance: Any,
    now_timestamp: float | None = None,
) -> dict[str, Any]:
    """Convert a single radar target snapshot into a room-space observation.

    Sensor-local raw_x is left/right and raw_y is forward. If y is missing or
    invalid, distance is used as raw_y. Both-zero targets are rejected.
    """
    sensor_id = str(sensor.get("id", ""))
    observation_id = f"{source_room_id}:{sensor_id}:{target_id}"

    observation: dict[str, Any] = {
        "id": observation_id,
        "x": 0.0,
        "y": 0.0,
        "raw_x": 0.0,
        "raw_y": 0.0,
        "source_room": source_room_id,
        "source_sensor": sensor_id,
        "source_target_id": target_id,
        "in_room": "",
        "valid": False,
        "last_seen": now_iso(now_timestamp),
    }

    raw_x = parse_ha_float(x)
    raw_y: float | None = None
    if y is not None and str(y).strip() != "":
        raw_y = parse_ha_float(y)
    if raw_y is None and distance is not None and str(distance).strip() != "":
        raw_y = parse_ha_float(distance)

    if raw_x is not None:
        observation["raw_x"] = raw_x
    if raw_y is not None:
        observation["raw_y"] = raw_y

    if raw_x is None or raw_y is None:
        return observation

    if raw_x == 0 and raw_y == 0:
        return observation

    sensor_x = float(sensor.get("x", 0.0))
    sensor_y = float(sensor.get("y", 0.0))
    rotation = float(sensor.get("rotation_degrees", 0.0))

    global_x, global_y = sensor_local_to_global(
        sensor_x, sensor_y, rotation, raw_x, raw_y
    )

    observation["x"] = global_x
    observation["y"] = global_y
    observation["in_room"] = find_containing_room(
        rooms, {"x": global_x, "y": global_y}
    )
    observation["valid"] = True
    return observation
