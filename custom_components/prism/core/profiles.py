"""Profile matching: label global radar targets using BLE device evidence.

Tuning constants are intentionally conservative and documented in README.md.
Evidence for a profile comes from its assigned BLE devices that were seen by a
scanner mapped to the target's room within the evidence window.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .geometry import point_distance
from .timeutil import parse_iso

# Evidence window and weights.
PROFILE_EVIDENCE_WINDOW_SECONDS = 15.0
PROFILE_MAIN_WEIGHT = 1.0
PROFILE_SECONDARY_WEIGHT = 0.6
PROFILE_MIN_CONFIDENCE = 0.30

# RSSI normalization (dBm): -50 or stronger -> 1.0, -105 or weaker -> 0.15.
# The wider weak-signal window keeps typical weak-but-usable advertisements
# (for example -80 dBm from a proxy in the next room) labellable.
RSSI_REFERENCE_DBM = -50.0
RSSI_FLOOR_DBM = -105.0
RSSI_MIN_FACTOR = 0.15

# Linear recency decay: 1.0 at age 0 down to 0.4 at the window edge.
RECENCY_MIN_FACTOR = 0.4

# Smooth floored BLE-vs-radar distance proximity multiplier. Distance
# estimates from RSSI are noisy, so absolute mismatch never has a hard cliff
# and never drops a sole valid candidate below the confidence threshold:
# proximity = exp(-|ln(ble/radar)| / DISTANCE_LOG_SCALE), mapped smoothly onto
# [DISTANCE_FACTOR_MIN, 1.0].
DISTANCE_FACTOR_MIN = 0.75
DISTANCE_LOG_SCALE = 0.9
# Relative mismatch penalty against competing targets of the same profile in
# the same room. The best distance-matching candidate keeps factor 1.0; worse
# candidates decay smoothly toward this floor as their log-distance error
# exceeds the best candidate's. Sole candidates have factor 1.0 (no competitor),
# so a valid single target still labels while wrong/far targets are suppressed
# when a clearly closer match exists for that profile.
DISTANCE_RELATIVE_FACTOR_MIN = 0.65
DISTANCE_RELATIVE_LOG_SCALE = 0.75
BLE_TX_POWER_DBM = -59.0
BLE_PATH_LOSS_EXPONENT = 2.0

# Stateful profile continuity/hysteresis. A previous profile assignment gives
# the same persistent target (or a newly reacquired target near the previous
# position/room within the grace window) a bounded tie-breaker boost only when
# the candidate already has valid raw evidence. The boost is anchored at an
# ``anchor_ts`` that is refreshed only when the assignment changes or the
# target/profile pair wins on raw evidence without continuity; otherwise it
# decays with movement and time from the anchor so stale/wrong prior labels
# cannot lock forever.
PROFILE_CONTINUITY_GRACE_SECONDS = 8.0
PROFILE_CONTINUITY_STATIONARY_RADIUS_MM = 500.0
PROFILE_CONTINUITY_DECAY_DISTANCE_MM = 1500.0
PROFILE_CONTINUITY_REACQUIRE_RADIUS_MM = 1200.0
PROFILE_CONTINUITY_MAX_MULTIPLIER = 1.4
# Small clock-skew tolerance for assignment/anchor timestamps slightly in future.
PROFILE_CONTINUITY_FUTURE_SKEW_SECONDS = 2.0


def estimate_ble_distance_mm(
    rssi: float,
    tx_power: float = BLE_TX_POWER_DBM,
    path_loss_exponent: float = BLE_PATH_LOSS_EXPONENT,
) -> float:
    """Estimate BLE distance in millimetres from RSSI (log-distance model)."""
    try:
        rssi_value = float(rssi)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(rssi_value) or path_loss_exponent <= 0:
        return 0.0
    exponent = (tx_power - rssi_value) / (10.0 * path_loss_exponent)
    # Clamp unreasonable exponent values to keep estimates finite and sane.
    exponent = max(-3.0, min(6.0, exponent))
    return 1000.0 * (10.0**exponent)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _radar_distance_to_room_sensor(
    target: Mapping[str, Any], rooms: Mapping[str, Mapping[str, Any]]
) -> float | None:
    room = rooms.get(str(target.get("in_room") or ""))
    if not room:
        return None
    sensors = room.get("sensors") or []
    tx = target.get("x")
    ty = target.get("y")
    if not isinstance(tx, (int, float)) or not isinstance(ty, (int, float)):
        return None

    best: float | None = None
    for sensor in sensors:
        sx = sensor.get("x")
        sy = sensor.get("y")
        if not isinstance(sx, (int, float)) or not isinstance(sy, (int, float)):
            continue
        distance = point_distance(float(tx), float(ty), float(sx), float(sy))
        if best is None or distance < best:
            best = distance
    return best


def _device_evidence(
    *,
    profile_device: Mapping[str, Any],
    device_record: Mapping[str, Any],
    target: Mapping[str, Any],
    target_room: str,
    radar_distance_mm: float | None,
    now_timestamp: float,
) -> dict[str, Any] | None:
    address = str(profile_device.get("address", "")).strip().upper()
    if not address:
        return None

    scanners = device_record.get("scanners") or {}
    best_evidence: dict[str, Any] | None = None

    for source, sighting in scanners.items():
        if not isinstance(sighting, Mapping):
            continue
        if str(sighting.get("area_id") or "") != target_room:
            continue

        seen_ts = parse_iso(sighting.get("last_seen"))
        if seen_ts is None:
            continue
        age = max(0.0, now_timestamp - seen_ts)
        if age > PROFILE_EVIDENCE_WINDOW_SECONDS:
            continue

        raw_rssi = sighting.get("rssi")
        try:
            rssi = float(raw_rssi)
        except (TypeError, ValueError):
            rssi = RSSI_FLOOR_DBM
        if not math.isfinite(rssi):
            rssi = RSSI_FLOOR_DBM

        main = bool(profile_device.get("main"))
        weight = PROFILE_MAIN_WEIGHT if main else PROFILE_SECONDARY_WEIGHT

        rssi_factor = _clamp(
            (rssi - RSSI_FLOOR_DBM) / (RSSI_REFERENCE_DBM - RSSI_FLOOR_DBM),
            RSSI_MIN_FACTOR,
            1.0,
        )
        recency_factor = 1.0 - (age / PROFILE_EVIDENCE_WINDOW_SECONDS) * (
            1.0 - RECENCY_MIN_FACTOR
        )
        recency_factor = _clamp(recency_factor, RECENCY_MIN_FACTOR, 1.0)

        distance_factor = 1.0
        distance_ratio: float | None = None
        distance_log_error: float | None = None
        ble_distance_mm = estimate_ble_distance_mm(rssi)
        if radar_distance_mm is not None and radar_distance_mm > 0 and ble_distance_mm > 0:
            ratio = max(ble_distance_mm / radar_distance_mm, 1e-6)
            distance_ratio = ratio
            distance_log_error = abs(math.log(ratio))
            proximity = math.exp(-distance_log_error / DISTANCE_LOG_SCALE)
            distance_factor = DISTANCE_FACTOR_MIN + (
                1.0 - DISTANCE_FACTOR_MIN
            ) * proximity

        score = weight * rssi_factor * recency_factor * distance_factor

        evidence = {
            "address": address,
            "device_name": str(device_record.get("name") or profile_device.get("name") or ""),
            "identity_type": device_record.get("identity_type"),
            "current_address": device_record.get("current_address"),
            "main": main,
            "weight": round(weight, 3),
            "rssi": round(rssi, 1),
            "scanner_source": str(source),
            "area_id": target_room,
            "age_seconds": round(age, 2),
            "rssi_factor": round(rssi_factor, 4),
            "recency_factor": round(recency_factor, 4),
            "distance_factor": round(distance_factor, 4),
            "distance_ratio": (
                round(distance_ratio, 3) if distance_ratio is not None else None
            ),
            "distance_log_error": (
                round(distance_log_error, 4)
                if distance_log_error is not None
                else None
            ),
            "ble_distance_mm": round(ble_distance_mm, 1),
            "radar_distance_mm": (
                round(radar_distance_mm, 1) if radar_distance_mm is not None else None
            ),
            "score": round(score, 4),
        }

        if best_evidence is None or evidence["score"] > best_evidence["score"]:
            best_evidence = evidence

    return best_evidence


def _mapping_timestamp(previous: Mapping[str, Any], keys: Sequence[str]) -> float | None:
    for key in keys:
        value = previous.get(key)
        if isinstance(value, bool) or value is None:
            continue
        try:
            timestamp = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(timestamp):
            return timestamp
    return None


def _assignment_timestamp(previous: Mapping[str, Any]) -> float | None:
    """Last time a profile label was assigned/confirmed (retention clock)."""
    return _mapping_timestamp(
        previous, ("last_assigned_ts", "updated_ts", "timestamp")
    )


def _anchor_timestamp(previous: Mapping[str, Any]) -> float | None:
    """When the continuity anchor was last established/refreshed.

    Legacy memory entries have no ``anchor_ts``; fall back to the assignment
    timestamp so their continuity still ages instead of locking forever.
    """
    anchor = _mapping_timestamp(
        previous,
        ("anchor_ts", "since_ts", "continuity_anchor_ts"),
    )
    if anchor is not None:
        return anchor
    return _assignment_timestamp(previous)


def _target_coordinates(target: Mapping[str, Any]) -> tuple[float, float] | None:
    x = target.get("x")
    y = target.get("y")
    if isinstance(x, bool) or isinstance(y, bool):
        return None
    if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
        return None
    if not math.isfinite(float(x)) or not math.isfinite(float(y)):
        return None
    return float(x), float(y)


def _continuity_prior(
    previous_assignments: Mapping[str, Mapping[str, Any]] | None,
    profile_id: str,
    target_id: str,
    targets: Mapping[str, Mapping[str, Any]],
    target: Mapping[str, Any],
    now_timestamp: float,
) -> dict[str, Any] | None:
    """Evaluate continuity/hysteresis for a candidate (target, profile) pair.

    Time decay uses the memory entry's anchor timestamp (legacy fallback:
    assignment timestamp), not the last-confirmation timestamp, so a prior
    kept alive purely by continuity ages out. Returns debug/evaluation info
    (``continuity_factor`` 0..1 and bounded ``score_multiplier``
    1..PROFILE_CONTINUITY_MAX_MULTIPLIER), or None when there is no usable
    previous assignment for this profile/target pair.
    """
    if not isinstance(previous_assignments, Mapping):
        return None
    previous = previous_assignments.get(profile_id)
    if not isinstance(previous, Mapping):
        return None
    previous_target_id = str(previous.get("target_id") or "")
    if not previous_target_id:
        return None

    previous_ts = _anchor_timestamp(previous)
    if previous_ts is None:
        return None
    age = max(0.0, now_timestamp - previous_ts)
    timestamp_future = (
        previous_ts - now_timestamp > PROFILE_CONTINUITY_FUTURE_SKEW_SECONDS
    )
    previous_coords = _target_coordinates(previous)
    current_coords = _target_coordinates(target)
    if previous_coords is None or current_coords is None:
        return None

    distance_moved = point_distance(
        current_coords[0], current_coords[1], previous_coords[0], previous_coords[1]
    )
    current_room = str(target.get("in_room") or "")
    previous_room = str(previous.get("in_room") or "")

    if timestamp_future or age > PROFILE_CONTINUITY_GRACE_SECONDS:
        match = (
            "same_target"
            if target_id == previous_target_id
            else "reacquired_target"
        )
        return {
            "previous_target_id": previous_target_id,
            "match": match,
            "previous_x": previous_coords[0],
            "previous_y": previous_coords[1],
            "previous_room": previous_room,
            "distance_moved_mm": round(distance_moved, 1),
            "age_seconds": round(age, 2),
            "spatial_factor": 0.0,
            "time_factor": 0.0,
            "continuity_factor": 0.0,
            "score_multiplier": 1.0,
            "applied": False,
        }

    if target_id == previous_target_id:
        match = "same_target"
        if distance_moved <= PROFILE_CONTINUITY_STATIONARY_RADIUS_MM:
            spatial_factor = 1.0
        elif distance_moved >= (
            PROFILE_CONTINUITY_STATIONARY_RADIUS_MM
            + PROFILE_CONTINUITY_DECAY_DISTANCE_MM
        ):
            spatial_factor = 0.0
        else:
            spatial_factor = _clamp(
                1.0
                - (distance_moved - PROFILE_CONTINUITY_STATIONARY_RADIUS_MM)
                / PROFILE_CONTINUITY_DECAY_DISTANCE_MM,
                0.0,
                1.0,
            )
    else:
        # While the previous target ID still exists it owns the profile's
        # continuity prior; another target must win on evidence instead.
        if previous_target_id in targets:
            return None
        match = "reacquired_target"
        # A briefly missing track may be reacquired under a new ID near the
        # previous position/room within the grace window. Both rooms must be
        # present and match so malformed memory cannot cross rooms.
        if not previous_room or not current_room or previous_room != current_room:
            spatial_factor = 0.0
        elif distance_moved <= PROFILE_CONTINUITY_STATIONARY_RADIUS_MM:
            spatial_factor = 1.0
        elif distance_moved >= PROFILE_CONTINUITY_REACQUIRE_RADIUS_MM:
            spatial_factor = 0.0
        else:
            spatial_factor = _clamp(
                1.0
                - (distance_moved - PROFILE_CONTINUITY_STATIONARY_RADIUS_MM)
                / (
                    PROFILE_CONTINUITY_REACQUIRE_RADIUS_MM
                    - PROFILE_CONTINUITY_STATIONARY_RADIUS_MM
                ),
                0.0,
                1.0,
            )

    if PROFILE_CONTINUITY_GRACE_SECONDS > 0:
        time_factor = _clamp(
            1.0 - age / PROFILE_CONTINUITY_GRACE_SECONDS, 0.0, 1.0
        )
    else:  # pragma: no cover - constant is always positive
        time_factor = 1.0
    continuity_factor = _clamp(spatial_factor * time_factor, 0.0, 1.0)
    multiplier = 1.0 + (
        PROFILE_CONTINUITY_MAX_MULTIPLIER - 1.0
    ) * continuity_factor
    return {
        "previous_target_id": previous_target_id,
        "match": match,
        "previous_x": previous_coords[0],
        "previous_y": previous_coords[1],
        "previous_room": previous_room,
        "distance_moved_mm": round(distance_moved, 1),
        "age_seconds": round(age, 2),
        "spatial_factor": round(spatial_factor, 4),
        "time_factor": round(time_factor, 4),
        "continuity_factor": round(continuity_factor, 4),
        "score_multiplier": round(multiplier, 4),
        "applied": continuity_factor > 0,
    }


def _target_raw_supported(target: Mapping[str, Any]) -> bool:
    evidence = target.get("profile_evidence")
    if isinstance(evidence, Mapping):
        return bool(evidence.get("raw_supported"))
    return False


def _valid_memory_entry(entry: Mapping[str, Any]) -> bool:
    """Return whether a previous memory entry has usable identity/position."""
    target_id = entry.get("target_id")
    if not isinstance(target_id, str) or not target_id.strip():
        return False
    if _target_coordinates(entry) is None:
        return False
    room = entry.get("in_room")
    if room is not None and not isinstance(room, str):
        return False
    return True


def update_profile_memory(
    labeled_targets: Mapping[str, Mapping[str, Any]],
    previous_assignments: Mapping[str, Mapping[str, Any]] | None,
    now_timestamp: float,
    *,
    valid_profile_ids: Iterable[str] | None = None,
    grace_seconds: float = PROFILE_CONTINUITY_GRACE_SECONDS,
) -> dict[str, dict[str, Any]]:
    """Return the next pure profile-assignment memory snapshot.

    Successful labels update the profile's target/position/room and
    ``last_assigned_ts``. The continuity anchor ``anchor_ts`` is refreshed
    only when the assignment changes (different/missing previous target) or
    when the label wins on raw evidence without continuity
    (``profile_evidence["raw_supported"]``); merely keeping a previous label
    alive through continuity leaves the anchor untouched so the bonus decays
    and a stale/wrong prior eventually yields to better raw evidence.
    Previously assigned profiles not labelled in this computation are kept
    (with their timestamps unchanged) until the grace window expires so brief
    radar target disappearance/reacquisition can preserve identity. Unknown/
    deleted profile IDs, malformed entries (missing/empty target_id,
    non-finite/non-numeric coordinates, or non-string in_room), and expired
    entries are pruned. The input mappings are never mutated.
    """
    valid_profiles = (
        {str(profile_id) for profile_id in valid_profile_ids}
        if valid_profile_ids is not None
        else None
    )
    previous_map: dict[str, Mapping[str, Any]] = {}
    if isinstance(previous_assignments, Mapping):
        for raw_profile_id, raw_entry in previous_assignments.items():
            profile_id = str(raw_profile_id or "")
            if not profile_id or not isinstance(raw_entry, Mapping):
                continue
            previous_map[profile_id] = raw_entry

    memory: dict[str, dict[str, Any]] = {}
    for profile_id, raw_entry in previous_map.items():
        if valid_profiles is not None and profile_id not in valid_profiles:
            continue
        if not _valid_memory_entry(raw_entry):
            continue
        assigned_ts = _assignment_timestamp(raw_entry)
        if assigned_ts is None:
            continue
        if assigned_ts - now_timestamp > PROFILE_CONTINUITY_FUTURE_SKEW_SECONDS:
            continue
        if now_timestamp - assigned_ts > grace_seconds:
            continue
        memory[profile_id] = copy.deepcopy(dict(raw_entry))

    for target_id in sorted(labeled_targets):
        target = labeled_targets[target_id]
        if not isinstance(target, Mapping):
            continue
        profile_id = str(target.get("profile_id") or "")
        if not profile_id:
            continue
        if valid_profiles is not None and profile_id not in valid_profiles:
            continue
        new_target_id = str(target.get("id") or target_id)
        previous = previous_map.get(profile_id)
        previous_target_id = (
            str(previous.get("target_id") or "")
            if isinstance(previous, Mapping)
            else ""
        )
        if previous_target_id != new_target_id:
            anchor_ts = float(now_timestamp)
        elif _target_raw_supported(target):
            anchor_ts = float(now_timestamp)
        else:
            anchor_ts = (
                _anchor_timestamp(previous)
                if isinstance(previous, Mapping)
                else None
            )
            if (
                anchor_ts is None
                or anchor_ts - now_timestamp
                > PROFILE_CONTINUITY_FUTURE_SKEW_SECONDS
            ):
                anchor_ts = float(now_timestamp)
        memory[profile_id] = {
            "target_id": new_target_id,
            "x": target.get("x"),
            "y": target.get("y"),
            "in_room": str(target.get("in_room") or ""),
            "last_assigned_ts": float(now_timestamp),
            "updated_ts": float(now_timestamp),
            "anchor_ts": float(anchor_ts),
        }
    return memory

def _select_assignments(
    candidates_by_target: Mapping[str, Sequence[Mapping[str, Any]]],
    score_key: str,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Greedy one-to-one profile->target assignment for a score field.

    Ranking confidence adjusts each candidate's score by its share against
    competing profiles for the same target. The input score is not pre-clamped
    so bounded continuity boosts remain distinguishable during thresholding and
    ranking; the stored display confidence is separately capped at 1.0.
    """
    pairs: list[dict[str, Any]] = []
    for target_id in sorted(candidates_by_target):
        items = candidates_by_target[target_id]
        total = sum(
            max(0.0, float(item.get(score_key, 0.0) or 0.0)) for item in items
        )
        if total <= 0:
            continue
        for item in items:
            score = max(0.0, float(item.get(score_key, 0.0) or 0.0))
            share = score / total
            ranking_confidence = score * (0.5 + 0.5 * share)
            if ranking_confidence < PROFILE_MIN_CONFIDENCE:
                continue
            pairs.append(
                {
                    "target_id": target_id,
                    "profile_id": str(item["profile_id"]),
                    "item": item,
                    "score": score,
                    "share": share,
                    "ranking_confidence": ranking_confidence,
                    "confidence": min(1.0, ranking_confidence),
                }
            )

    pairs.sort(
        key=lambda pair: (
            -pair["ranking_confidence"],
            pair["target_id"],
            pair["profile_id"],
        )
    )
    selected: dict[tuple[str, str], dict[str, Any]] = {}
    used_targets: set[str] = set()
    used_profiles: set[str] = set()
    for pair in pairs:
        target_id = pair["target_id"]
        profile_id = pair["profile_id"]
        if target_id in used_targets or profile_id in used_profiles:
            continue
        if pair["ranking_confidence"] < PROFILE_MIN_CONFIDENCE:
            continue
        selected[(target_id, profile_id)] = pair
        used_targets.add(target_id)
        used_profiles.add(profile_id)
    return selected


def label_targets(
    targets: Mapping[str, Mapping[str, Any]],
    ble_devices: Sequence[Mapping[str, Any]],
    rooms: Mapping[str, Mapping[str, Any]],
    profiles: Sequence[Mapping[str, Any]],
    now_timestamp: float,
    *,
    previous_assignments: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Return target copies annotated with profile labels and evidence debug info.

    ``previous_assignments`` is an optional read-only profile memory map
    (profile_id -> {target_id, x, y, in_room, anchor_ts, last_assigned_ts/
    updated_ts}) used as a bounded continuity tie-breaker. This function never
    mutates it; callers update memory with :func:`update_profile_memory`.
    """
    result: dict[str, dict[str, Any]] = {}
    for target_id, raw_target in targets.items():
        target = copy.deepcopy(dict(raw_target))
        target["profile_id"] = None
        target["profile_name"] = None
        target["profile_color"] = None
        target["profile_confidence"] = 0.0
        target["profile_evidence"] = None
        result[str(target_id)] = target

    if not profiles:
        return result

    devices_by_address: dict[str, Mapping[str, Any]] = {}
    for device in ble_devices:
        address = str(device.get("address", "")).strip().upper()
        if address:
            devices_by_address[address] = device

    # Build per-(target, profile) evidence candidates before applying the
    # relative distance-mismatch penalty against competing targets.
    candidates_by_target: dict[str, list[dict[str, Any]]] = {}
    relative_groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for target_id in sorted(result):
        target = result[target_id]
        target_room = str(target.get("in_room") or "")
        if not target_room:
            continue
        radar_distance = _radar_distance_to_room_sensor(target, rooms)

        for profile in profiles:
            profile_id = str(profile.get("id") or "")
            if not profile_id:
                continue
            profile_devices = profile.get("devices") or []
            evidences: list[dict[str, Any]] = []
            for profile_device in profile_devices:
                if not isinstance(profile_device, Mapping):
                    continue
                address = str(profile_device.get("address", "")).strip().upper()
                device_record = devices_by_address.get(address)
                if device_record is None:
                    continue
                evidence = _device_evidence(
                    profile_device=profile_device,
                    device_record=device_record,
                    target=target,
                    target_room=target_room,
                    radar_distance_mm=radar_distance,
                    now_timestamp=now_timestamp,
                )
                if evidence is not None:
                    evidences.append(evidence)

            if not evidences:
                continue
            evidences.sort(key=lambda item: (-item["score"], item["address"]))
            best_evidence = evidences[0]
            log_error = best_evidence.get("distance_log_error")
            if not isinstance(log_error, (int, float)) or isinstance(log_error, bool):
                log_error = None
            elif not math.isfinite(float(log_error)):
                log_error = None
            candidate = {
                "profile_id": profile_id,
                "profile_name": str(profile.get("name") or profile_id),
                "profile_color": str(profile.get("color") or "#2ec4b6"),
                "evidences": evidences,
                "distance_log_error": (
                    float(log_error) if log_error is not None else None
                ),
                "raw_score": max(
                    0.0, min(1.0, float(best_evidence["score"]))
                ),
            }
            candidates_by_target.setdefault(target_id, []).append(candidate)
            relative_groups.setdefault((profile_id, target_room), []).append(
                candidate
            )

    # Relative distance mismatch penalty among targets competing within the
    # same profile/room. Sole candidates keep factor 1.0; candidates with a
    # larger log-distance error than the best-matching target decay smoothly
    # to DISTANCE_RELATIVE_FACTOR_MIN (no discontinuity).
    for group in relative_groups.values():
        errors = [
            candidate["distance_log_error"]
            for candidate in group
            if candidate["distance_log_error"] is not None
        ]
        best_error = min(errors) if errors else None
        for candidate in group:
            log_error = candidate["distance_log_error"]
            if best_error is None or log_error is None:
                relative_factor = 1.0
            else:
                delta = max(0.0, float(log_error) - float(best_error))
                relative_factor = DISTANCE_RELATIVE_FACTOR_MIN + (
                    1.0 - DISTANCE_RELATIVE_FACTOR_MIN
                ) * math.exp(-delta / DISTANCE_RELATIVE_LOG_SCALE)
            candidate["relative_distance_factor"] = round(relative_factor, 4)
            for evidence in candidate["evidences"]:
                evidence["relative_distance_factor"] = round(relative_factor, 4)
                evidence["score"] = round(
                    float(evidence["score"]) * relative_factor, 4
                )
            candidate["evidences"].sort(
                key=lambda item: (-item["score"], item["address"])
            )
            candidate["raw_score"] = max(
                0.0,
                min(1.0, float(candidate["evidences"][0]["score"])),
            )

    # Raw threshold is enforced before continuity: continuity never rescues
    # evidence below PROFILE_MIN_CONFIDENCE.
    scored_by_target: dict[str, list[dict[str, Any]]] = {}
    for target_id in sorted(candidates_by_target):
        target = result[target_id]
        scored: list[dict[str, Any]] = []
        for candidate in candidates_by_target[target_id]:
            raw_score = max(
                0.0, min(1.0, float(candidate.get("raw_score", 0.0) or 0.0))
            )
            if raw_score < PROFILE_MIN_CONFIDENCE:
                continue
            continuity = _continuity_prior(
                previous_assignments,
                candidate["profile_id"],
                target_id,
                result,
                target,
                now_timestamp,
            )
            multiplier = (
                float(continuity.get("score_multiplier", 1.0))
                if continuity is not None
                else 1.0
            )
            multiplier = _clamp(
                multiplier, 1.0, PROFILE_CONTINUITY_MAX_MULTIPLIER
            )
            scored.append(
                {
                    **candidate,
                    "raw_score": raw_score,
                    "rank_score": raw_score * multiplier,
                    "continuity": continuity,
                }
            )
        if scored:
            scored_by_target[target_id] = scored

    if not scored_by_target:
        return result

    # Determine which final labels would also win on raw evidence alone (no
    # continuity) so memory can refresh its anchor only for raw-supported
    # assignments; continuity-only retention keeps aging toward its grace end.
    raw_selected = _select_assignments(scored_by_target, "raw_score")
    selected = _select_assignments(scored_by_target, "rank_score")

    for (target_id, profile_id), pair in sorted(selected.items()):
        item = pair["item"]
        target = result[target_id]
        total_rank = sum(
            max(0.0, float(other.get("rank_score", 0.0) or 0.0))
            for other in scored_by_target[target_id]
        )
        competing = []
        for other in scored_by_target[target_id]:
            if other["profile_id"] == profile_id:
                continue
            other_score = max(0.0, float(other.get("rank_score", 0.0) or 0.0))
            competing.append(
                {
                    "profile_id": other["profile_id"],
                    "profile_name": other["profile_name"],
                    "score": round(other_score, 3),
                    "raw_score": round(
                        max(0.0, float(other.get("raw_score", 0.0) or 0.0)),
                        3,
                    ),
                    "share": (
                        round(other_score / total_rank, 3)
                        if total_rank > 0
                        else 0.0
                    ),
                }
            )
        raw_score = max(0.0, float(item.get("raw_score", 0.0) or 0.0))
        rank_score = max(0.0, float(item.get("rank_score", 0.0) or 0.0))
        pair_evidence = {
            "profile_score": round(min(1.0, rank_score), 3),
            "raw_profile_score": round(raw_score, 3),
            "profile_rank_score": round(rank_score, 3),
            "profile_share": round(float(pair["share"]), 3),
            "profile_confidence": round(float(pair["confidence"]), 3),
            "min_confidence": PROFILE_MIN_CONFIDENCE,
            "evidence_window_seconds": PROFILE_EVIDENCE_WINDOW_SECONDS,
            "continuity": item.get("continuity"),
            "raw_supported": (target_id, profile_id) in raw_selected,
            "devices": item["evidences"],
            "competing_profiles": competing,
        }
        target["profile_id"] = profile_id
        target["profile_name"] = item["profile_name"]
        target["profile_color"] = item["profile_color"]
        target["profile_confidence"] = round(float(pair["confidence"]), 3)
        target["profile_evidence"] = pair_evidence

    return result
