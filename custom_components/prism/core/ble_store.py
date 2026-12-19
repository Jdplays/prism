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
    ) -> bool:
        """Record one advertisement. Returns True when it was accepted."""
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

        record = self.devices.get(key)
        if record is None:
            record = {
                "address": key,
                "name": clean_name,
                "rssi": rssi_value,
                "best_rssi": rssi_value,
                "first_seen_ts": now,
                "last_seen_ts": now,
                "seen_count": 0,
                "scanners": {},
            }
            self.devices[key] = record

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
