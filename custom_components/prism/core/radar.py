"""Radar entity ID helpers and snapshot building."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any

from .transform import transform_target_to_observation

_PREFIX_CLEAN_RE = re.compile(r"^sensor\.")


def normalize_entity_prefix(prefix: Any) -> str:
    """Normalize a user-entered radar entity prefix."""
    if prefix is None:
        return ""
    text = str(prefix).strip().lower()
    text = _PREFIX_CLEAN_RE.sub("", text)
    return text


def radar_entity_ids(entity_prefix: Any, target_count: Any = 3) -> list[str]:
    """Return x/y/distance entity IDs for a radar prefix, in target order."""
    prefix = normalize_entity_prefix(entity_prefix)
    if not prefix:
        return []
    try:
        count = int(target_count)
    except (TypeError, ValueError):
        count = 3
    count = max(1, min(3, count))
    entity_ids: list[str] = []
    for target_number in range(1, count + 1):
        entity_ids.append(f"sensor.{prefix}_target_{target_number}_x")
        entity_ids.append(f"sensor.{prefix}_target_{target_number}_y")
        entity_ids.append(f"sensor.{prefix}_target_{target_number}_distance")
    return entity_ids


def radar_target_entity_ids(entity_prefix: Any, target_number: int) -> dict[str, str]:
    """Return the x/y/distance entity IDs for one radar target."""
    prefix = normalize_entity_prefix(entity_prefix)
    return {
        "x": f"sensor.{prefix}_target_{target_number}_x",
        "y": f"sensor.{prefix}_target_{target_number}_y",
        "distance": f"sensor.{prefix}_target_{target_number}_distance",
    }


def build_sensor_observations(
    rooms: Mapping[str, Mapping[str, Any]],
    room_id: str,
    sensor: Mapping[str, Any],
    get_state_value: Callable[[str], Any],
    now_timestamp: float | None = None,
) -> list[dict[str, Any]]:
    """Build a snapshot of observations for one radar sensor.

    ``get_state_value(entity_id)`` should return the HA state string (or None).
    """
    prefix = normalize_entity_prefix(sensor.get("entity_prefix", ""))
    try:
        target_count = int(sensor.get("target_count", 3))
    except (TypeError, ValueError):
        target_count = 3
    target_count = max(1, min(3, target_count))

    observations: list[dict[str, Any]] = []
    if not prefix:
        return observations

    for target_number in range(1, target_count + 1):
        ids = radar_target_entity_ids(prefix, target_number)
        x = get_state_value(ids["x"])
        y = get_state_value(ids["y"])
        distance = get_state_value(ids["distance"])
        observations.append(
            transform_target_to_observation(
                rooms,
                room_id,
                sensor,
                target_number,
                x,
                y,
                distance,
                now_timestamp,
            )
        )
    return observations
