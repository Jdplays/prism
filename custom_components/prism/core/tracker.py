"""Global target clustering, persistent IDs, and expiry."""

from __future__ import annotations

import secrets
from collections import deque
from collections.abc import Mapping
from typing import Any

from .geometry import point_distance
from .timeutil import now_iso, parse_iso

DEDUPE_DISTANCE_MM = 750.0
DEDUPE_WINDOW_SECONDS = 0.5
TARGET_MATCH_DISTANCE_MM = 1000.0
TARGET_TTL_SECONDS = 0.75
# Bound the recent-ID cache so memory stays bounded. 48-bit random IDs keep
# the practical collision probability with older expired IDs negligible.
RECENT_ID_CACHE_SIZE = 4096


class TargetTracker:
    """Keeps global target identities alive across observation updates.

    New observation clusters are matched to existing targets by proximity;
    only unmatched clusters get a new identity. Targets expire after 750 ms
    without observations. Active target IDs and the most recent
    ``RECENT_ID_CACHE_SIZE`` issued IDs are never reused; older expired IDs
    use fresh 48-bit random tokens via ``secrets.token_hex(6)``.
    """

    def __init__(self) -> None:
        self._targets: dict[str, dict[str, Any]] = {}
        self._recent_ids: deque[str] = deque()
        self._recent_id_set: set[str] = set()

    def update(
        self,
        observations: Mapping[str, Mapping[str, Any]],
        now_timestamp: float,
    ) -> dict[str, dict[str, Any]]:
        """Cluster observations and update persistent global targets."""
        for target_id, target in list(self._targets.items()):
            if now_timestamp - float(target["last_seen_ts"]) > TARGET_TTL_SECONDS:
                del self._targets[target_id]

        clusters = build_observation_clusters(observations)
        candidates = [build_cluster_candidate(cluster, now_timestamp) for cluster in clusters]
        assigned_ids = match_candidates(self._targets, candidates)

        for index, candidate in enumerate(candidates):
            target_id = assigned_ids[index] or self._new_id()
            self._targets[target_id] = {
                "id": target_id,
                "x": candidate["x"],
                "y": candidate["y"],
                "in_room": candidate["in_room"],
                "last_seen_ts": candidate["last_seen_ts"],
                "last_seen": candidate["last_seen"],
                "observation_ids": list(candidate["observation_ids"]),
                "confidence": candidate["confidence"],
            }

        result: dict[str, dict[str, Any]] = {}
        for target_id in sorted(self._targets):
            target = self._targets[target_id]
            result[target_id] = {
                "id": target["id"],
                "x": target["x"],
                "y": target["y"],
                "in_room": target["in_room"],
                "last_seen": target["last_seen"],
                "observation_ids": list(target["observation_ids"]),
                "confidence": target["confidence"],
            }
        return result

    def _new_id(self) -> str:
        while True:
            target_id = f"gt_{secrets.token_hex(6)}"
            if target_id not in self._recent_id_set and target_id not in self._targets:
                self._recent_ids.append(target_id)
                self._recent_id_set.add(target_id)
                while len(self._recent_ids) > RECENT_ID_CACHE_SIZE:
                    evicted = self._recent_ids.popleft()
                    self._recent_id_set.discard(evicted)
                return target_id


def build_observation_clusters(
    observations: Mapping[str, Mapping[str, Any]],
) -> list[list[dict[str, Any]]]:
    """Greedily cluster valid observations within 750 mm and 500 ms."""
    valid = sorted_valid_observations(observations)
    clusters: list[list[dict[str, Any]]] = []

    for observation in valid:
        cluster_index = _find_matching_cluster(observation, clusters)
        if cluster_index == -1:
            clusters.append([dict(observation)])
        else:
            clusters[cluster_index].append(dict(observation))
    return clusters


def sorted_valid_observations(
    observations: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Return valid observations sorted deterministically by time then ID."""
    valid = [
        dict(observation)
        for observation in observations.values()
        if observation.get("valid")
    ]
    valid.sort(key=_observation_sort_key)
    return valid


def _observation_sort_key(observation: Mapping[str, Any]) -> tuple[float, str]:
    ts = parse_iso(observation.get("last_seen"))
    return (ts if ts is not None else float("-inf"), str(observation.get("id", "")))


def _find_matching_cluster(
    observation: Mapping[str, Any], clusters: list[list[dict[str, Any]]]
) -> int:
    for index, cluster in enumerate(clusters):
        if _can_join_cluster(observation, cluster):
            return index
    return -1


def _can_join_cluster(
    observation: Mapping[str, Any], cluster: list[dict[str, Any]]
) -> bool:
    for existing in cluster:
        distance = point_distance(
            float(observation.get("x", 0.0)),
            float(observation.get("y", 0.0)),
            float(existing.get("x", 0.0)),
            float(existing.get("y", 0.0)),
        )
        if distance > DEDUPE_DISTANCE_MM:
            continue
        delta = _observation_time_delta(observation, existing)
        if delta is None:
            continue
        if delta <= DEDUPE_WINDOW_SECONDS:
            return True
    return False


def _observation_time_delta(
    first: Mapping[str, Any], second: Mapping[str, Any]
) -> float | None:
    first_ts = parse_iso(first.get("last_seen"))
    second_ts = parse_iso(second.get("last_seen"))
    if first_ts is None or second_ts is None:
        return None
    return abs(first_ts - second_ts)


def build_cluster_candidate(
    cluster: list[dict[str, Any]], now_timestamp: float
) -> dict[str, Any]:
    """Average a cluster into a global target candidate."""
    count = len(cluster)
    x = sum(float(obs.get("x", 0.0)) for obs in cluster) / count
    y = sum(float(obs.get("y", 0.0)) for obs in cluster) / count
    observation_ids = sorted(str(obs.get("id", "")) for obs in cluster)

    latest_ts: float | None = None
    latest_raw = ""
    for observation in cluster:
        ts = parse_iso(observation.get("last_seen"))
        if ts is None:
            continue
        if latest_ts is None or ts > latest_ts:
            latest_ts = ts
            latest_raw = str(observation.get("last_seen", ""))

    if latest_raw == "":
        latest_ts = now_timestamp
        latest_raw = now_iso(now_timestamp)

    return {
        "x": x,
        "y": y,
        "in_room": _cluster_room(cluster),
        "last_seen_ts": latest_ts if latest_ts is not None else now_timestamp,
        "last_seen": latest_raw,
        "observation_ids": observation_ids,
        "confidence": cluster_confidence(cluster),
    }


def _cluster_room(cluster: list[dict[str, Any]]) -> str:
    room_counts: dict[str, int] = {}
    for observation in cluster:
        in_room = str(observation.get("in_room") or "")
        if not in_room:
            continue
        room_counts[in_room] = room_counts.get(in_room, 0) + 1

    best_room = ""
    best_count = 0
    for room in sorted(room_counts):
        count = room_counts[room]
        if count > best_count:
            best_room = room
            best_count = count
    return best_room


def cluster_confidence(cluster: list[dict[str, Any]]) -> float:
    sensors = {
        (str(obs.get("source_room", "")), str(obs.get("source_sensor", "")))
        for obs in cluster
    }
    confidence = 0.5 + max(0, len(sensors) - 1) * 0.25
    return min(confidence, 0.95)


def match_candidates(
    targets: Mapping[str, Mapping[str, Any]],
    candidates: list[dict[str, Any]],
) -> list[str | None]:
    """Greedily assign existing targets to candidates by nearest distance."""
    matches: list[tuple[float, int, str]] = []
    for candidate_index, candidate in enumerate(candidates):
        for target_id in sorted(targets):
            target = targets[target_id]
            distance = point_distance(
                float(candidate["x"]),
                float(candidate["y"]),
                float(target["x"]),
                float(target["y"]),
            )
            if distance > TARGET_MATCH_DISTANCE_MM:
                continue
            matches.append((distance, candidate_index, target_id))

    matches.sort(key=lambda item: (item[0], item[1], item[2]))

    assigned: list[str | None] = [None] * len(candidates)
    used_candidates: set[int] = set()
    used_targets: set[str] = set()
    for _distance, candidate_index, target_id in matches:
        if candidate_index in used_candidates or target_id in used_targets:
            continue
        assigned[candidate_index] = target_id
        used_candidates.add(candidate_index)
        used_targets.add(target_id)
    return assigned
