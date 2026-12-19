"""Radar multipath ghost observation filter."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

# Radar multipath ghosts often appear at roughly integer multiples of a real
# target's range along a similar bearing. Only the 2x bounce is filtered.
GHOST_RANGE_RATIO_MIN = 1.6
GHOST_RANGE_RATIO_MAX = 2.4
GHOST_BEARING_TOLERANCE_DEGREES = 12.0


def is_ghost_observation(
    candidate: Mapping[str, Any], observations: Sequence[Mapping[str, Any]]
) -> bool:
    """Return True if candidate looks like a farther multipath ghost."""
    candidate_raw_x = float(candidate.get("raw_x", 0.0))
    candidate_raw_y = float(candidate.get("raw_y", 0.0))
    candidate_range = math.hypot(candidate_raw_x, candidate_raw_y)
    if candidate_range <= 0:
        return False

    candidate_bearing = math.atan2(candidate_raw_x, candidate_raw_y)
    tolerance = math.radians(GHOST_BEARING_TOLERANCE_DEGREES)

    for other in observations:
        if other is candidate or other.get("id") == candidate.get("id"):
            continue
        if not other.get("valid"):
            continue

        other_raw_x = float(other.get("raw_x", 0.0))
        other_raw_y = float(other.get("raw_y", 0.0))
        other_range = math.hypot(other_raw_x, other_raw_y)
        if other_range <= 0 or other_range >= candidate_range:
            continue

        ratio = candidate_range / other_range
        if ratio < GHOST_RANGE_RATIO_MIN or ratio > GHOST_RANGE_RATIO_MAX:
            continue

        bearing_delta = abs(
            candidate_bearing - math.atan2(other_raw_x, other_raw_y)
        )
        if bearing_delta > math.pi:
            bearing_delta = 2 * math.pi - bearing_delta

        if bearing_delta <= tolerance:
            return True

    return False


def filter_ghost_observations(
    observations: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Remove multipath ghost observations from one sensor snapshot."""
    filtered: list[dict[str, Any]] = []
    for observation in observations:
        if not observation.get("valid") or not is_ghost_observation(
            observation, observations
        ):
            filtered.append(dict(observation))
    return filtered
