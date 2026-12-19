"""In-memory observation/target store with snapshot replacement semantics."""

from __future__ import annotations

import copy
import json
import time
from collections.abc import Mapping, Sequence
from typing import Any

from .ghost import filter_ghost_observations
from .timeutil import now_iso, parse_iso
from .tracker import TargetTracker

OBSERVATION_TTL_SECONDS = 0.5


class TrackingStore:
    """Owns current observations and global targets.

    A sensor snapshot replaces every observation for that room/sensor so
    target IDs dropped from a snapshot disappear immediately. Callers drive
    time: pass now_timestamp explicitly for deterministic behavior/tests.
    """

    def __init__(self) -> None:
        self.observations: dict[str, dict[str, Any]] = {}
        self.global_targets: dict[str, dict[str, Any]] = {}
        self.tracker = TargetTracker()
        self.updated_at = now_iso()
        self._signature = self._compute_signature()

    def replace_sensor_observations(
        self,
        room_id: str,
        sensor_id: str,
        observations: Sequence[Mapping[str, Any]],
        now_timestamp: float | None = None,
    ) -> bool:
        """Replace all observations from one sensor with a new snapshot."""
        return self.replace_sensor_snapshots(
            [(room_id, sensor_id, observations)], now_timestamp
        )

    def replace_sensor_snapshots(
        self,
        snapshots: Sequence[
            tuple[str, str, Sequence[Mapping[str, Any]]]
        ],
        now_timestamp: float | None = None,
        valid_sensor_keys: set[tuple[str, str]] | None = None,
    ) -> bool:
        """Atomically replace snapshots for several sensors with one tracker update."""
        now = time.time() if now_timestamp is None else now_timestamp
        keys = {(str(room_id), str(sensor_id)) for room_id, sensor_id, _ in snapshots}

        for observation_id, observation in list(self.observations.items()):
            key = (
                str(observation.get("source_room", "")),
                str(observation.get("source_sensor", "")),
            )
            if key in keys:
                del self.observations[observation_id]
            elif valid_sensor_keys is not None and key not in valid_sensor_keys:
                del self.observations[observation_id]

        for _room_id, _sensor_id, observations in snapshots:
            for observation in filter_ghost_observations(observations):
                if not observation.get("valid"):
                    continue
                self.observations[str(observation["id"])] = dict(observation)

        self._cleanup_old_observations(now)
        self.global_targets = self.tracker.update(self.observations, now)
        return self._finalize(now)

    def tick(self, now_timestamp: float | None = None) -> bool:
        """Prune expired observations/targets and recompute targets."""
        now = time.time() if now_timestamp is None else now_timestamp
        self._cleanup_old_observations(now)
        self.global_targets = self.tracker.update(self.observations, now)
        return self._finalize(now)

    def retain_sensors(
        self, valid_sensor_keys: set[tuple[str, str]], now_timestamp: float | None = None
    ) -> bool:
        """Drop observations for sensors no longer present in configuration."""
        now = time.time() if now_timestamp is None else now_timestamp
        removed = False
        for observation_id, observation in list(self.observations.items()):
            key = (
                str(observation.get("source_room", "")),
                str(observation.get("source_sensor", "")),
            )
            if key not in valid_sensor_keys:
                del self.observations[observation_id]
                removed = True
        self.global_targets = self.tracker.update(self.observations, now)
        changed = self._finalize(now)
        return changed or removed

    def _cleanup_old_observations(self, now_timestamp: float) -> None:
        for observation_id, observation in list(self.observations.items()):
            last_seen = parse_iso(observation.get("last_seen"))
            if last_seen is None or now_timestamp - last_seen > OBSERVATION_TTL_SECONDS:
                del self.observations[observation_id]

    def _compute_signature(self) -> str:
        return json.dumps(
            {
                "observations": self.observations,
                "global_targets": self.global_targets,
            },
            sort_keys=True,
            separators=(",", ":"),
        )

    def _finalize(self, now_timestamp: float) -> bool:
        signature = self._compute_signature()
        if signature == self._signature:
            return False
        self._signature = signature
        self.updated_at = now_iso(now_timestamp)
        return True

    def get_state(self) -> dict[str, Any]:
        """Return a copy of the current state payload."""
        return {
            "updated_at": self.updated_at,
            "observations": copy.deepcopy(self.observations),
            "global_targets": copy.deepcopy(self.global_targets),
        }
