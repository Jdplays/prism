"""Profile matching: label global radar targets using BLE device evidence.

Tuning constants are intentionally conservative and documented in README.md.
Evidence for a profile comes from its assigned BLE devices that were seen by a
scanner mapped to the target's room within the evidence window.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping, Sequence
from typing import Any

from .geometry import point_distance
from .timeutil import parse_iso

# Evidence window and weights.
PROFILE_EVIDENCE_WINDOW_SECONDS = 15.0
PROFILE_MAIN_WEIGHT = 1.0
PROFILE_SECONDARY_WEIGHT = 0.6
PROFILE_MIN_CONFIDENCE = 0.30

# RSSI normalization (dBm): -50 or stronger -> 1.0, -95 or weaker -> 0.15.
RSSI_REFERENCE_DBM = -50.0
RSSI_FLOOR_DBM = -95.0
RSSI_MIN_FACTOR = 0.15

# Linear recency decay: 1.0 at age 0 down to 0.4 at the window edge.
RECENCY_MIN_FACTOR = 0.4

# Optional BLE-vs-radar distance proximity multiplier.
DISTANCE_FACTOR_MIN = 0.85
DISTANCE_LOG_SCALE = 0.9
BLE_TX_POWER_DBM = -59.0
BLE_PATH_LOSS_EXPONENT = 2.0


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
        ble_distance_mm = estimate_ble_distance_mm(rssi)
        if radar_distance_mm is not None and radar_distance_mm > 0 and ble_distance_mm > 0:
            ratio = max(ble_distance_mm / radar_distance_mm, 1e-6)
            proximity = math.exp(-abs(math.log(ratio)) / DISTANCE_LOG_SCALE)
            distance_factor = DISTANCE_FACTOR_MIN + (1.0 - DISTANCE_FACTOR_MIN) * proximity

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
            "ble_distance_mm": round(ble_distance_mm, 1),
            "radar_distance_mm": (
                round(radar_distance_mm, 1) if radar_distance_mm is not None else None
            ),
            "score": round(score, 4),
        }

        if best_evidence is None or evidence["score"] > best_evidence["score"]:
            best_evidence = evidence

    return best_evidence


def label_targets(
    targets: Mapping[str, Mapping[str, Any]],
    ble_devices: Sequence[Mapping[str, Any]],
    rooms: Mapping[str, Mapping[str, Any]],
    profiles: Sequence[Mapping[str, Any]],
    now_timestamp: float,
) -> dict[str, dict[str, Any]]:
    """Return target copies annotated with profile labels and evidence debug info."""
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

    # Build candidate pairs: one best score per (target, profile).
    pairs: list[dict[str, Any]] = []
    for target_id in sorted(result):
        target = result[target_id]
        target_room = str(target.get("in_room") or "")
        if not target_room:
            continue
        radar_distance = _radar_distance_to_room_sensor(target, rooms)

        profile_scores: list[dict[str, Any]] = []
        for profile in profiles:
            profile_id = str(profile.get("id") or "")
            if not profile_id:
                continue
            profile_devices = profile.get("devices") or []
            evidences: list[dict[str, Any]] = []
            for profile_device in profile_devices:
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
            profile_score = max(0.0, min(1.0, float(evidences[0]["score"])))
            if profile_score <= 0:
                continue
            profile_scores.append(
                {
                    "profile_id": profile_id,
                    "profile_name": str(profile.get("name") or profile_id),
                    "profile_color": str(profile.get("color") or "#2ec4b6"),
                    "score": profile_score,
                    "evidences": evidences,
                }
            )

        if not profile_scores:
            continue

        total_score = sum(item["score"] for item in profile_scores)
        if total_score <= 0:
            continue

        for item in profile_scores:
            share = item["score"] / total_score
            # Confidence is reduced when competing profiles have similar evidence
            # for this target; a sole candidate keeps its full evidence score.
            confidence = item["score"] * (0.5 + 0.5 * share)
            item["share"] = share
            item["confidence"] = min(1.0, confidence)

        for item in profile_scores:
            if item["confidence"] < PROFILE_MIN_CONFIDENCE:
                continue

            competing = [
                {
                    "profile_id": other["profile_id"],
                    "profile_name": other["profile_name"],
                    "score": round(other["score"], 3),
                    "share": round(other["share"], 3),
                }
                for other in profile_scores
                if other["profile_id"] != item["profile_id"]
            ]
            pair_evidence = {
                "profile_score": round(item["score"], 3),
                "profile_share": round(item["share"], 3),
                "profile_confidence": round(item["confidence"], 3),
                "min_confidence": PROFILE_MIN_CONFIDENCE,
                "evidence_window_seconds": PROFILE_EVIDENCE_WINDOW_SECONDS,
                "devices": item["evidences"],
                "competing_profiles": competing,
            }
            pairs.append(
                {
                    "target_id": target_id,
                    "profile_id": item["profile_id"],
                    "profile_name": item["profile_name"],
                    "profile_color": item["profile_color"],
                    "confidence": item["confidence"],
                    "evidence": pair_evidence,
                }
            )

    # Greedy one-to-one assignment: each profile labels at most one target and
    # each target receives at most one profile. Deterministic tie-breaking.
    pairs.sort(
        key=lambda item: (
            -item["confidence"],
            item["target_id"],
            item["profile_id"],
        )
    )
    used_targets: set[str] = set()
    used_profiles: set[str] = set()
    for pair in pairs:
        target_id = pair["target_id"]
        profile_id = pair["profile_id"]
        if target_id in used_targets or profile_id in used_profiles:
            continue
        if pair["confidence"] < PROFILE_MIN_CONFIDENCE:
            continue
        target = result[target_id]
        target["profile_id"] = profile_id
        target["profile_name"] = pair["profile_name"]
        target["profile_color"] = pair["profile_color"]
        target["profile_confidence"] = round(pair["confidence"], 3)
        target["profile_evidence"] = pair["evidence"]
        used_targets.add(target_id)
        used_profiles.add(profile_id)

    return result
