"""In-memory BLE device sightings store with configurable noise filtering."""

from __future__ import annotations

import math
import time
from collections.abc import Mapping
from typing import Any

from .timeutil import now_iso


class BleDeviceStore:
    """Stores discovered BLE devices and per-scanner sightings.

    Noise filtering settings:
      * min_rssi: advertisements weaker than this are ignored entirely.
      * retention_seconds: devices and scanner sightings unseen for longer are pruned.
      * min_seen: devices need at least this many accepted advertisements to appear
        in snapshots.
    """

    def __init__(
        self,
        min_rssi: float = -90.0,
        retention_seconds: float = 300.0,
        min_seen: int = 2,
    ) -> None:
        self.min_rssi = float(min_rssi)
        self.retention_seconds = float(retention_seconds)
        self.min_seen = int(min_seen)
        self.devices: dict[str, dict[str, Any]] = {}
        self.last_prune_changed = False

    def update_settings(
        self,
        min_rssi: float | None = None,
        retention_seconds: float | None = None,
        min_seen: int | None = None,
    ) -> None:
        """Apply new filter settings without discarding stored sightings."""
        if min_rssi is not None:
            self.min_rssi = float(min_rssi)
        if retention_seconds is not None:
            self.retention_seconds = float(retention_seconds)
        if min_seen is not None:
            self.min_seen = int(min_seen)

    def record(
        self,
        address: str,
        name: str | None,
        rssi: Any,
        source: str | None,
        now_timestamp: float | None = None,
        *,
        current_address: str | None = None,
        identity_type: str | None = None,
    ) -> bool:
        """Record one advertisement. Returns True when it was accepted.

        ``address`` is the canonical device identity key. For devices whose
        advertised address rotates (for example Home Assistant Private BLE
        Devices), ``current_address`` preserves the latest raw advertised
        address and ``identity_type`` records how the identity was resolved.
        """
        if not isinstance(address, str) or not address.strip():
            return False
        try:
            rssi_value = float(rssi)
        except (TypeError, ValueError):
            return False
        if not math.isfinite(rssi_value):
            return False
        if rssi_value < self.min_rssi:
            return False

        now = time.time() if now_timestamp is None else now_timestamp
        key = address.strip().upper()
        clean_name = str(name).strip() if isinstance(name, str) and name.strip() else None
        scanner_source = (
            str(source).strip() if isinstance(source, str) and source.strip() else "unknown"
        )
        clean_current_address = (
            str(current_address).strip().upper()
            if isinstance(current_address, str) and current_address.strip()
            else None
        )
        clean_identity_type = (
            str(identity_type).strip()
            if isinstance(identity_type, str) and identity_type.strip()
            else None
        )

        record = self.devices.get(key)
        if record is None:
            record = {
                "address": key,
                "name": clean_name,
                "current_address": clean_current_address or key,
                "identity_type": clean_identity_type,
                "rssi": rssi_value,
                "best_rssi": rssi_value,
                "first_seen_ts": now,
                "last_seen_ts": now,
                "seen_count": 0,
                "scanners": {},
            }
            self.devices[key] = record
        else:
            if clean_current_address:
                record["current_address"] = clean_current_address
            if clean_identity_type:
                record["identity_type"] = clean_identity_type
            if "current_address" not in record:
                record["current_address"] = key
            record.setdefault("identity_type", None)

        if clean_name:
            record["name"] = clean_name
        record["rssi"] = rssi_value
        record["best_rssi"] = max(float(record["best_rssi"]), rssi_value)
        record["last_seen_ts"] = now
        record["seen_count"] = int(record["seen_count"]) + 1

        scanners: dict[str, dict[str, Any]] = record["scanners"]
        sighting = scanners.get(scanner_source)
        if sighting is None:
            scanners[scanner_source] = {
                "rssi": rssi_value,
                "best_rssi": rssi_value,
                "first_seen_ts": now,
                "last_seen_ts": now,
                "seen_count": 1,
            }
        else:
            sighting["rssi"] = rssi_value
            sighting["best_rssi"] = max(float(sighting["best_rssi"]), rssi_value)
            sighting["last_seen_ts"] = now
            sighting["seen_count"] = int(sighting["seen_count"]) + 1

        return True

    def update_identity(
        self,
        address: str,
        *,
        name: str | None = None,
        current_address: str | None = None,
        identity_type: str | None = None,
    ) -> bool:
        """Update stored identity metadata without counting a new sighting.

        Returns True when an existing record's fields changed.
        """
        if not isinstance(address, str) or not address.strip():
            return False
        record = self.devices.get(address.strip().upper())
        if record is None:
            return False
        changed = False
        clean_name = str(name).strip() if isinstance(name, str) and name.strip() else None
        if clean_name and record.get("name") != clean_name:
            record["name"] = clean_name
            changed = True
        clean_current = (
            str(current_address).strip().upper()
            if isinstance(current_address, str) and current_address.strip()
            else None
        )
        if clean_current and record.get("current_address") != clean_current:
            record["current_address"] = clean_current
            changed = True
        if "current_address" not in record:
            record["current_address"] = record.get("address")
            changed = True
        clean_identity_type = (
            str(identity_type).strip()
            if isinstance(identity_type, str) and identity_type.strip()
            else None
        )
        if clean_identity_type and record.get("identity_type") != clean_identity_type:
            record["identity_type"] = clean_identity_type
            changed = True
        record.setdefault("identity_type", None)
        return changed

    def migrate_device(
        self,
        source_address: str,
        target_address: str,
        *,
        name: str | None = None,
        current_address: str | None = None,
        identity_type: str | None = None,
    ) -> bool:
        """Move/remove a source device record when it resolves to an identity.

        If ``target_address`` has no record yet, the source record is rekeyed
        to the canonical target (preserving sightings/scanners) and updated
        with the supplied identity metadata. When the target already exists,
        the duplicate source record is removed and canonical data is kept.
        Returns True when the store changed.
        """
        if not isinstance(source_address, str) or not source_address.strip():
            return False
        if not isinstance(target_address, str) or not target_address.strip():
            return False
        source_key = source_address.strip().upper()
        target_key = target_address.strip().upper()
        if source_key == target_key:
            return False
        source = self.devices.get(source_key)
        if source is None:
            return False
        clean_name = str(name).strip() if isinstance(name, str) and name.strip() else None
        clean_current = (
            str(current_address).strip().upper()
            if isinstance(current_address, str) and current_address.strip()
            else None
        )
        clean_identity_type = (
            str(identity_type).strip()
            if isinstance(identity_type, str) and identity_type.strip()
            else None
        )
        target = self.devices.get(target_key)
        if target is None:
            self.devices[target_key] = source
            del self.devices[source_key]
            source["address"] = target_key
            if clean_name:
                source["name"] = clean_name
            if clean_current:
                source["current_address"] = clean_current
            elif "current_address" not in source:
                source["current_address"] = target_key
            if clean_identity_type:
                source["identity_type"] = clean_identity_type
            else:
                source.setdefault("identity_type", None)
            return True

        # Merge raw fallback sightings into an existing canonical record so
        # fresher raw scanner data is not lost before duplicate removal.
        source_first = source.get("first_seen_ts")
        target_first = target.get("first_seen_ts")
        if source_first is not None:
            if target_first is None or float(source_first) < float(target_first):
                target["first_seen_ts"] = source_first
        source_last = source.get("last_seen_ts")
        target_last = target.get("last_seen_ts")
        source_is_newer = False
        if source_last is not None:
            if target_last is None or float(source_last) > float(target_last):
                target["last_seen_ts"] = source_last
                source_is_newer = True
        if source_is_newer and "rssi" in source:
            target["rssi"] = source["rssi"]
        elif "rssi" not in target and "rssi" in source:
            target["rssi"] = source["rssi"]
        if "best_rssi" in source:
            try:
                source_best = float(source["best_rssi"])
            except (TypeError, ValueError):
                source_best = None
            if source_best is not None:
                try:
                    target_best = float(target.get("best_rssi", source_best))
                except (TypeError, ValueError):
                    target_best = source_best
                target["best_rssi"] = max(target_best, source_best)
        try:
            target["seen_count"] = int(target.get("seen_count", 0)) + int(
                source.get("seen_count", 0)
            )
        except (TypeError, ValueError):
            pass
        if not target.get("name") and source.get("name"):
            target["name"] = source["name"]
        if clean_name:
            target["name"] = clean_name
        if clean_current:
            target["current_address"] = clean_current
        elif "current_address" not in target:
            target["current_address"] = target_key
        if clean_identity_type:
            target["identity_type"] = clean_identity_type
        else:
            target.setdefault("identity_type", None)

        target_scanners = target.setdefault("scanners", {})
        source_scanners = source.get("scanners") or {}
        if isinstance(source_scanners, Mapping):
            for scanner, source_sighting in source_scanners.items():
                if not isinstance(source_sighting, Mapping):
                    continue
                existing = target_scanners.get(scanner)
                if not isinstance(existing, dict):
                    target_scanners[scanner] = dict(source_sighting)
                    continue
                # Merge scanner sighting: preserve envelope/counts and choose
                # RSSI from the more recent sighting per scanner.
                for field in ("first_seen_ts",):
                    if source_sighting.get(field) is not None:
                        current_value = existing.get(field)
                        if current_value is None or float(source_sighting[field]) < float(
                            current_value
                        ):
                            existing[field] = source_sighting[field]
                source_sighting_last = source_sighting.get("last_seen_ts")
                existing_last = existing.get("last_seen_ts")
                if source_sighting_last is not None and (
                    existing_last is None
                    or float(source_sighting_last) > float(existing_last)
                ):
                    existing["last_seen_ts"] = source_sighting_last
                    if "rssi" in source_sighting:
                        existing["rssi"] = source_sighting["rssi"]
                elif "rssi" not in existing and "rssi" in source_sighting:
                    existing["rssi"] = source_sighting["rssi"]
                if "best_rssi" in source_sighting:
                    try:
                        existing_best = float(
                            existing.get("best_rssi", source_sighting["best_rssi"])
                        )
                        source_best = float(source_sighting["best_rssi"])
                        existing["best_rssi"] = max(existing_best, source_best)
                    except (TypeError, ValueError):
                        pass
                try:
                    existing["seen_count"] = int(
                        existing.get("seen_count", 0)
                    ) + int(source_sighting.get("seen_count", 0))
                except (TypeError, ValueError):
                    pass
        del self.devices[source_key]
        return True

    def remove_device(self, address: str) -> bool:
        """Remove a stored device record by address. Returns True if removed."""
        if not isinstance(address, str) or not address.strip():
            return False
        return self.devices.pop(address.strip().upper(), None) is not None

    def prune(self, now_timestamp: float | None = None) -> set[str]:
        """Prune stale devices/scanner sightings; returns removed addresses."""
        now = time.time() if now_timestamp is None else now_timestamp
        cutoff = now - self.retention_seconds
        removed: set[str] = set()
        changed = False

        for address, record in list(self.devices.items()):
            if float(record["last_seen_ts"]) < cutoff:
                del self.devices[address]
                removed.add(address)
                changed = True
                continue
            scanners: dict[str, dict[str, Any]] = record["scanners"]
            for source, sighting in list(scanners.items()):
                if float(sighting["last_seen_ts"]) < cutoff:
                    del scanners[source]
                    changed = True
            if not scanners:
                del self.devices[address]
                removed.add(address)
                changed = True
        self.last_prune_changed = changed
        return removed

    def scanner_sources(self) -> list[str]:
        """Return every scanner source currently referenced by stored devices."""
        sources: set[str] = set()
        for record in self.devices.values():
            sources.update(record["scanners"].keys())
        return sorted(sources)

    def snapshot(
        self,
        now_timestamp: float | None = None,
        include_filtered: bool = False,
    ) -> list[dict[str, Any]]:
        """Return serializable device records sorted by address.

        By default applies the min_seen and min_rssi visibility filters.
        ``now_timestamp`` is accepted for API symmetry with prune/tick callers;
        retention pruning is performed explicitly by :meth:`prune`.
        """
        del now_timestamp
        result: list[dict[str, Any]] = []
        for address in sorted(self.devices):
            record = self.devices[address]
            if not include_filtered:
                if int(record["seen_count"]) < self.min_seen:
                    continue
                if float(record["best_rssi"]) < self.min_rssi:
                    continue

            scanners: dict[str, dict[str, Any]] = {}
            for source in sorted(record["scanners"]):
                sighting = record["scanners"][source]
                scanners[source] = {
                    "rssi": sighting["rssi"],
                    "best_rssi": sighting["best_rssi"],
                    "seen_count": sighting["seen_count"],
                    "first_seen": now_iso(sighting["first_seen_ts"]),
                    "last_seen": now_iso(sighting["last_seen_ts"]),
                }

            result.append(
                {
                    "address": address,
                    "name": record.get("name") or "",
                    "current_address": record.get("current_address") or address,
                    "identity_type": record.get("identity_type"),
                    "rssi": record["rssi"],
                    "best_rssi": record["best_rssi"],
                    "seen_count": record["seen_count"],
                    "first_seen": now_iso(record["first_seen_ts"]),
                    "last_seen": now_iso(record["last_seen_ts"]),
                    "scanners": scanners,
                }
            )
        return result

    def get_device(self, address: str) -> Mapping[str, Any] | None:
        """Return a stored device record by address."""
        if not isinstance(address, str):
            return None
        return self.devices.get(address.strip().upper())
