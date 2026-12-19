"""Home Assistant runtime hub for PRISM.

The hub wires HA state changes, the Bluetooth stack, persistent storage,
the pure tracking/profile core, websocket consumers, and the sidebar panel.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
import time
from collections.abc import Callable, Mapping
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

from homeassistant.components import bluetooth as bluetooth_component
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store

from .const import (
    BLE_BROADCAST_INTERVAL_SECONDS,
    DOMAIN,
    STORAGE_KEY,
    STORAGE_VERSION,
    TICK_INTERVAL_SECONDS,
    VERSION,
)
from .core.ble_store import BleDeviceStore
from .core.profiles import label_targets, update_profile_memory
from .core.radar import (
    build_sensor_observations,
    normalize_entity_prefix,
    radar_entity_ids,
)
from .core.store import TrackingStore
from .core.timeutil import now_iso
from .core.transform import is_valid_target_values, parse_ha_float
from .core.validation import (
    default_settings,
    normalize_settings,
    validate_profiles,
    validate_rooms,
)

_LOGGER = logging.getLogger(__name__)

_RADAR_ENTITY_RE = re.compile(r"^sensor\.(.+)_target_(\d+)_x$")
_NO_MATCH = object()
_BLE_ADV_DEDUPE_SECONDS = 0.03
_AREA_CACHE_TTL_SECONDS = 5.0
_BLE_ADV_SUBSCRIPTION_CAP = 512
_BLE_ADV_AUX_CAP = _BLE_ADV_SUBSCRIPTION_CAP * 2
_BLE_ADV_RETRY_SECONDS = 30.0
_BLE_RECONCILE_INTERVAL_SECONDS = 30.0
_MAC_CONNECTION_TYPES = {"mac", "bluetooth"}
_BLUETOOTH_SCANNER_ENTRIES_CAP = 256
_PRIVATE_BLE_DOMAIN = "private_ble_device"
_PRIVATE_BLE_IDENTITY_TYPE = "private_ble_device"
_PRIVATE_BLE_REFRESH_TTL_SECONDS = 5.0
_PRIVATE_BLE_ONDEMAND_REFRESH_TTL_SECONDS = 1.0
_PRIVATE_BLE_MAX_ENTRIES = 256
_PRIVATE_BLE_KNOWN_ADDRESSES_CAP = 16
_MISSING = object()


def _field(obj: Any, name: str, default: Any = None) -> Any:
    """Read an attribute or mapping key defensively from HA records."""
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _device_config_entry_ids(device: Any) -> list[str]:
    """Return device config-entry IDs using the supported singular field.

    HA 2026.10 deprecates ``DeviceEntry.config_entries`` in favor of
    ``config_entry_id``. Only fall back to the legacy collection when the
    singular attribute is genuinely absent (older HA / test fakes).
    """
    legacy: Any = None
    if isinstance(device, Mapping):
        if "config_entry_id" in device:
            singular = device.get("config_entry_id")
            return [str(singular)] if singular else []
        legacy = device.get("config_entries")
    else:
        singular = getattr(device, "config_entry_id", _MISSING)
        if singular is not _MISSING:
            return [str(singular)] if singular else []
        legacy = getattr(device, "config_entries", None)
    if not legacy:
        return []
    if isinstance(legacy, bytes):
        legacy = legacy.decode(errors="ignore")
    if isinstance(legacy, str):
        return [legacy] if legacy else []
    try:
        return [str(entry_id) for entry_id in legacy if entry_id]
    except TypeError:
        return []


def _normalize_irk(value: Any) -> str:
    """Return a 32-char uppercase hex IRK, or an empty string if invalid.

    Accepts optional whitespace, an optional case-insensitive ``irk:`` prefix,
    and ``:``, ``-``, or whitespace separators. Any other character is rejected.
    """
    if not isinstance(value, str):
        return ""
    text = value.strip()
    text = re.sub(r"(?i)^irk\s*:\s*", "", text)
    cleaned = re.sub(r"[:\-\s]+", "", text)
    if len(cleaned) == 32 and all(ch in "0123456789ABCDEFabcdef" for ch in cleaned):
        return cleaned.upper()
    return ""


def _private_ble_key(irk: str) -> str:
    return f"PRIVATE_BLE:{irk}"


def _is_generic_private_ble_name(value: Any) -> bool:
    if not isinstance(value, str):
        return True
    text = value.strip()
    if not text:
        return True
    lower = text.casefold()
    if lower in {
        "ble device tracker",
        "private ble device",
        "private ble device tracker",
    }:
        return True
    return bool(re.match(r"^private ble device [0-9a-f]{6}$", lower))


_MAC_BARE_RE = re.compile(r"^[0-9A-Fa-f]{12}$")
_MAC_SEPARATED_RE = re.compile(
    r"^[0-9A-Fa-f]{2}([:-])[0-9A-Fa-f]{2}(?:\1[0-9A-Fa-f]{2}){4}$"
)


def _normalize_mac(value: Any) -> str:
    """Return 12 uppercase hex chars for standard MAC forms only.

    Accepts a trimmed bare 12-hex address or six two-hex groups using a
    consistent ``:`` or ``-`` separator. Arbitrary strings containing 12 hex
    characters (for example ``proxy-111111111111``) are not MAC addresses and
    normalize to an empty string so they cannot alias MAC-valued scanner keys.
    """
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if _MAC_BARE_RE.match(text):
        return text.upper()
    if _MAC_SEPARATED_RE.match(text):
        return re.sub(r"[:-]", "", text).upper()
    return ""


def _add_unique_mapping(target: dict[str, str | None], key: str, area_id: str) -> None:
    """Map key to area_id, marking conflicting entries as ambiguous (None)."""
    if not key:
        return
    if key not in target:
        target[key] = area_id
    elif target[key] != area_id:
        target[key] = None


def _safe_unsub(unsub: Callable[[], Any] | None) -> None:
    if unsub is None:
        return
    try:
        unsub()
    except Exception:  # pragma: no cover - defensive cleanup
        _LOGGER.debug("Error during PRISM unsubscribe", exc_info=True)


class PrismHub:
    """Runtime for the single PRISM config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        del entry  # single-instance integration; runtime hub owns config state
        self.hass = hass
        self._store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.data: dict[str, Any] = {
            "rooms": {},
            "profiles": [],
            "settings": default_settings(),
        }
        self.tracking = TrackingStore()
        self.ble = BleDeviceStore()
        self._profile_memory: dict[str, dict[str, Any]] = {}
        self._profile_memory_prior: dict[str, dict[str, Any]] = {}
        self._profile_memory_prior_ts: float | None = None

        self._radar_unsubs: dict[tuple[str, str], Callable[[], None]] = {}
        self._unsub_tick: Callable[[], None] | None = None
        self._stopped = False

        runtime = hass.data.get(DOMAIN)
        if not isinstance(runtime, dict):
            runtime = {}
            hass.data[DOMAIN] = runtime
        shared_listeners = runtime.setdefault(
            "listeners", {"state": set(), "ble": set()}
        )
        # Listener registries live at the hass.data runtime level so active
        # WebSocket subscriptions survive an integration reload/recreate hub.
        self._state_listeners: set[Callable[[dict[str, Any]], None]] = shared_listeners[
            "state"
        ]
        self._ble_listeners: set[Callable[[dict[str, Any]], None]] = shared_listeners[
            "ble"
        ]
        self._last_state_signature: str | None = None
        self._last_ble_signature: str | None = None
        self._latest_state_payload: dict[str, Any] | None = None
        self._latest_ble_payload: dict[str, Any] | None = None
        self._last_ble_publish_ts = 0.0
        self._ble_dirty = False
        self._save_lock = asyncio.Lock()
        self._config_revision = int(runtime.setdefault("config_revision", 1))

        self._areas_cache: tuple[float, list[dict[str, str]]] | None = None
        self._scanner_lookup_cache: tuple[float, dict[str, dict[str, str | None]]] | None = None

        self._bluetooth: Any = None
        self._ble_available = False
        self._ble_error: str | None = None
        self._ble_discovery_unsub: Callable[[], Any] | None = None
        self._ble_adv_unsubs: dict[str, Callable[[], Any]] = {}
        self._ble_adv_retry_after: dict[str, float] = {}
        self._ble_adv_last_used: dict[str, float] = {}
        self._ble_adv_failure_logged = False
        self._last_ble_ad: dict[str, tuple[tuple[Any, ...], float]] = {}
        self._ble_service_info_cache: dict[str, Any] = {}
        self._last_ble_reconcile_ts = 0.0

        self._private_ble_identities: dict[str, dict[str, Any]] = {}
        self._private_ble_address_map: dict[str, str] = {}
        self._private_ble_known_addresses: dict[str, list[str]] = {}
        self._private_ble_last_refresh_ts: float | None = None
        self._private_ble_last_ondemand_refresh_ts: float | None = None

    def _invalidate_registry_caches(self) -> None:
        self._areas_cache = None
        self._scanner_lookup_cache = None
        self._private_ble_last_refresh_ts = None
        self._private_ble_last_ondemand_refresh_ts = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def async_start(self) -> None:
        """Load configuration, register HA hooks, and start timers."""
        self._stopped = False
        self._profile_memory = {}
        self._profile_memory_prior = {}
        self._profile_memory_prior_ts = None
        self._invalidate_registry_caches()
        runtime = self.hass.data.get(DOMAIN)
        if isinstance(runtime, dict):
            self._config_revision = int(runtime.setdefault("config_revision", 1))
        await self._async_load_data()

        from .panel import async_register_panel
        from .websocket_api import async_register_websocket_commands

        async_register_websocket_commands(self.hass)
        await async_register_panel(self.hass)

        now = time.time()
        self._rebuild_radar_subscriptions()
        self._refresh_all_sensors(now, publish=False)
        self._setup_bluetooth()

        self._unsub_tick = async_track_time_interval(
            self.hass,
            self._async_tick,
            timedelta(seconds=TICK_INTERVAL_SECONDS),
        )

        self._publish_state(now, force=True)
        self._publish_ble(now, force=True)
        self._last_ble_publish_ts = now

        _LOGGER.info(
            "PRISM started with %d rooms, %d profiles, %d radar sensor(s)%s",
            len(self.data["rooms"]),
            len(self.data["profiles"]),
            sum(len(room.get("sensors", [])) for room in self.data["rooms"].values()),
            "" if self._ble_available else f" (BLE unavailable: {self._ble_error})",
        )

    async def async_stop(self) -> None:
        """Cancel listeners/timers, cleanup Bluetooth, and remove the panel."""
        self._stopped = True
        self._profile_memory.clear()
        self._profile_memory_prior = {}
        self._profile_memory_prior_ts = None
        if self._unsub_tick is not None:
            _safe_unsub(self._unsub_tick)
            self._unsub_tick = None

        for unsub in list(self._radar_unsubs.values()):
            _safe_unsub(unsub)
        self._radar_unsubs.clear()

        self._stop_bluetooth()
        # Listener registries are shared in hass.data and intentionally kept so
        # existing WebSocket subscriptions receive events from the next hub.

        try:
            from .panel import async_unregister_panel

            await async_unregister_panel(self.hass)
        except Exception:  # pragma: no cover - defensive cleanup
            _LOGGER.debug("Error removing PRISM panel", exc_info=True)

        _LOGGER.info("PRISM stopped")

    async def _async_load_data(self) -> None:
        raw = await self._store.async_load()
        if not isinstance(raw, Mapping):
            raw = {}

        rooms: dict[str, Any] = {}
        if "rooms" in raw:
            try:
                rooms = validate_rooms(raw.get("rooms") or {})
            except ValueError as err:
                _LOGGER.error("Ignoring invalid stored PRISM rooms: %s", err)
                rooms = {}

        profiles: list[dict[str, Any]] = []
        if "profiles" in raw:
            try:
                profiles = validate_profiles(raw.get("profiles") or [])
            except ValueError as err:
                _LOGGER.error("Ignoring invalid stored PRISM profiles: %s", err)
                profiles = []

        settings = default_settings()
        if "settings" in raw:
            try:
                settings = normalize_settings(raw.get("settings") or {})
            except ValueError as err:
                _LOGGER.error("Ignoring invalid stored PRISM settings: %s", err)
                settings = default_settings()

        self.data = {"rooms": rooms, "profiles": profiles, "settings": settings}
        self.ble = BleDeviceStore(
            min_rssi=float(settings["ble_min_rssi"]),
            retention_seconds=float(settings["ble_retention_seconds"]),
            min_seen=int(settings["ble_min_seen"]),
        )

    # ------------------------------------------------------------------
    # Radar ingest
    # ------------------------------------------------------------------
    def _get_state_value(self, entity_id: str) -> str | None:
        state = self.hass.states.get(entity_id)
        return state.state if state is not None else None

    def _rebuild_radar_subscriptions(self) -> None:
        for unsub in list(self._radar_unsubs.values()):
            _safe_unsub(unsub)
        self._radar_unsubs.clear()

        for room_id, room in sorted(self.data["rooms"].items()):
            for sensor in room.get("sensors", []):
                sensor_id = str(sensor.get("id", ""))
                entity_ids = radar_entity_ids(
                    sensor.get("entity_prefix", ""),
                    int(sensor.get("target_count", 3)),
                )
                if not entity_ids or not sensor_id:
                    continue

                def _make_callback(room_key: str, sensor_key: str):
                    @callback
                    def _on_state_change(_event: Any) -> None:
                        if self._stopped:
                            return
                        now = time.time()
                        self._refresh_sensor(room_key, sensor_key, now)
                        self._publish_state(now)

                    return _on_state_change

                try:
                    unsub = async_track_state_change_event(
                        self.hass,
                        entity_ids,
                        _make_callback(room_id, sensor_id),
                    )
                except Exception as err:  # pragma: no cover - defensive
                    _LOGGER.warning(
                        "Could not subscribe radar entities for %s/%s: %s",
                        room_id,
                        sensor_id,
                        err,
                    )
                    continue
                self._radar_unsubs[(room_id, sensor_id)] = unsub

    def _find_sensor(
        self, room_id: str, sensor_id: str
    ) -> tuple[Mapping[str, Any] | None, dict[str, Any] | None]:
        room = self.data["rooms"].get(room_id)
        if not isinstance(room, dict):
            return None, None
        for sensor in room.get("sensors", []):
            if str(sensor.get("id", "")) == sensor_id:
                return room, sensor
        return room, None

    def _refresh_sensor(self, room_id: str, sensor_id: str, now: float) -> bool:
        _room, sensor = self._find_sensor(room_id, sensor_id)
        if sensor is None:
            return False
        try:
            observations = build_sensor_observations(
                self.data["rooms"],
                room_id,
                sensor,
                self._get_state_value,
                now,
            )
            return self.tracking.replace_sensor_snapshots(
                [(room_id, sensor_id, observations)], now
            )
        except Exception:  # pragma: no cover - never break event loop
            _LOGGER.exception(
                "Failed to refresh radar sensor %s/%s", room_id, sensor_id
            )
            return False

    def _refresh_all_sensors(self, now: float, publish: bool = True) -> None:
        """Refresh all sensor snapshots with a single tracker update per call."""
        snapshots: list[tuple[str, str, list[dict[str, Any]]]] = []
        valid_keys: set[tuple[str, str]] = set()
        for room_id, room in sorted(self.data["rooms"].items()):
            for sensor in room.get("sensors", []):
                sensor_id = str(sensor.get("id", ""))
                if not sensor_id:
                    continue
                valid_keys.add((room_id, sensor_id))
                try:
                    observations = build_sensor_observations(
                        self.data["rooms"],
                        room_id,
                        sensor,
                        self._get_state_value,
                        now,
                    )
                except Exception:  # pragma: no cover - defensive
                    _LOGGER.exception(
                        "Failed to build radar snapshot for %s/%s",
                        room_id,
                        sensor_id,
                    )
                    continue
                snapshots.append((room_id, sensor_id, observations))
        self.tracking.replace_sensor_snapshots(
            snapshots, now, valid_sensor_keys=valid_keys
        )
        if publish:
            self._publish_state(now)

    # ------------------------------------------------------------------
    # Area / registry lookups
    # ------------------------------------------------------------------
    def get_areas(self, *, force: bool = False) -> list[dict[str, str]]:
        """Return HA Areas sorted for room selection UI (short-TTL cached)."""
        now = time.time()
        if (
            not force
            and self._areas_cache is not None
            and now - self._areas_cache[0] < _AREA_CACHE_TTL_SECONDS
        ):
            return [dict(area) for area in self._areas_cache[1]]
        try:
            registry = ar.async_get(self.hass)
            if hasattr(registry, "async_list_areas"):
                areas = registry.async_list_areas()
            else:  # pragma: no cover - older HA
                areas = list(getattr(registry, "areas", {}).values())
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.debug("Could not read area registry: %s", err)
            return []

        result = []
        for area in areas:
            area_id = getattr(area, "id", None)
            name = getattr(area, "name", None)
            if area_id:
                result.append({"id": str(area_id), "name": str(name or area_id)})
        result.sort(key=lambda item: (item["name"].casefold(), item["id"]))
        self._areas_cache = (now, result)
        return [dict(area) for area in result]

    def _area_name_map(self) -> dict[str, str]:
        return {area["id"]: area["name"] for area in self.get_areas()}

    def _scanner_lookup(self, *, force: bool = False) -> dict[str, dict[str, str | None]]:
        """Build typed, collision-safe scanner token maps to HA Area IDs.

        Keys are grouped by token type (MAC, identifier value, device ID,
        config entry ID). Conflicting values map to None and are ignored on
        resolution instead of silently using last-wins.
        """
        now = time.time()
        if (
            not force
            and self._scanner_lookup_cache is not None
            and now - self._scanner_lookup_cache[0] < _AREA_CACHE_TTL_SECONDS
        ):
            return self._scanner_lookup_cache[1]

        lookup: dict[str, dict[str, str | None]] = {
            "mac": {},
            "bluetooth_sources": {},
            "bluetooth_source_names": {},
            "identifiers": {},
            "device_ids": {},
            "config_entries": {},
        }
        entry_areas: dict[str, set[str]] = {}
        try:
            registry = dr.async_get(self.hass)
            if registry is None:
                raise RuntimeError("device registry unavailable")
            device_list = [
                (_field(device, "id") or key, device)
                for key, device in self._iter_registry_items(
                    registry, "devices", "_devices"
                )
            ]
            device_list.sort(key=lambda item: str(item[0] or ""))
            for device_id_key, device in device_list:
                area_id = _field(device, "area_id")
                if not area_id:
                    continue
                area_key = str(area_id)
                device_id = _field(device, "id") or device_id_key
                if device_id:
                    _add_unique_mapping(
                        lookup["device_ids"], str(device_id).strip().upper(), area_key
                    )
                connections = _field(device, "connections") or ()
                try:
                    for connection in connections:
                        try:
                            conn_type, value = connection
                        except (TypeError, ValueError):
                            continue
                        if str(conn_type).strip().lower() not in _MAC_CONNECTION_TYPES:
                            continue
                        mac = _normalize_mac(value)
                        if mac:
                            _add_unique_mapping(lookup["mac"], mac, area_key)
                except TypeError:
                    pass
                identifiers = _field(device, "identifiers") or ()
                try:
                    for identifier in identifiers:
                        try:
                            _domain, value = identifier
                        except (TypeError, ValueError):
                            continue
                        text = str(value).strip().upper()
                        if text:
                            _add_unique_mapping(lookup["identifiers"], text, area_key)
                            mac = _normalize_mac(value)
                            if mac:
                                _add_unique_mapping(lookup["mac"], mac, area_key)
                except TypeError:
                    pass
                for entry_id in _device_config_entry_ids(device):
                    if entry_id:
                        entry_areas.setdefault(
                            entry_id.strip().upper(), set()
                        ).add(area_key)
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.debug("Could not read device registry scanner mapping: %s", err)

        for entry_key, areas in entry_areas.items():
            # Shared config entries are only usable when all devices agree.
            lookup["config_entries"][entry_key] = (
                next(iter(areas)) if len(areas) == 1 else None
            )

        # HA Bluetooth scanner config entries (one per remote scanner/proxy)
        # carry the scanner's advertised source alongside source_device_id /
        # source_config_entry_id. ESPHome BLE proxy source MACs often differ
        # from the device's Wi-Fi/network MAC, so map them explicitly. MAC
        # scanner tokens and non-MAC source names live in separate namespaces
        # so an arbitrary source name can never alias a MAC key.
        for entry in self._bluetooth_scanner_entries():
            try:
                data = _field(entry, "data")
                if not isinstance(data, Mapping):
                    continue
                area_id: str | None = None
                source_device_id = data.get("source_device_id")
                if source_device_id:
                    mapped = lookup["device_ids"].get(
                        str(source_device_id).strip().upper()
                    )
                    if mapped:
                        area_id = str(mapped)
                if not area_id:
                    source_entry_id = data.get("source_config_entry_id")
                    if source_entry_id:
                        mapped = lookup["config_entries"].get(
                            str(source_entry_id).strip().upper()
                        )
                        if mapped:
                            area_id = str(mapped)
                if not area_id:
                    continue
                unique_id = _field(entry, "unique_id")
                source = data.get("source")
                for candidate in (unique_id, source):
                    if not isinstance(candidate, str) or not candidate.strip():
                        continue
                    mac = _normalize_mac(candidate)
                    if mac:
                        _add_unique_mapping(
                            lookup["bluetooth_sources"], mac, area_id
                        )
                    else:
                        _add_unique_mapping(
                            lookup["bluetooth_source_names"],
                            candidate.strip().upper(),
                            area_id,
                        )
            except Exception as err:
                _LOGGER.debug(
                    "Skipping malformed Bluetooth scanner config entry: %s", err
                )
                continue

        self._scanner_lookup_cache = (now, lookup)
        return lookup

    def _bluetooth_scanner_entries(self) -> list[Any]:
        """Return HA ``bluetooth`` config entries defensively, sorted."""
        try:
            config_entries = getattr(self.hass, "config_entries", None)
            async_entries = (
                getattr(config_entries, "async_entries", None)
                if config_entries is not None
                else None
            )
        except Exception as err:
            _LOGGER.debug("Could not access config entries API: %s", err)
            return []
        if not callable(async_entries):
            return []
        try:
            try:
                entries = async_entries("bluetooth")
            except TypeError:
                entries = async_entries(domain="bluetooth")
        except Exception as err:
            _LOGGER.debug("Could not read Bluetooth config entries: %s", err)
            return []
        if entries is None or isinstance(entries, (str, bytes, Mapping)):
            return []
        try:
            result = list(entries)
        except Exception:
            return []

        keyed_entries: list[tuple[str, Any]] = []
        for entry in result:
            try:
                entry_id = str(_field(entry, "entry_id") or "")
            except Exception as err:
                _LOGGER.debug(
                    "Skipping malformed Bluetooth scanner entry: %s", err
                )
                continue
            keyed_entries.append((entry_id, entry))
        keyed_entries.sort(key=lambda item: item[0])
        return [
            entry
            for _entry_id, entry in keyed_entries[:_BLUETOOTH_SCANNER_ENTRIES_CAP]
        ]

    def _resolve_scanner_area(
        self,
        source: Any,
        lookup: Mapping[str, Mapping[str, str | None]] | None = None,
    ) -> str:
        if not isinstance(source, str) or not source.strip():
            return ""
        normalized = source.strip().upper()

        mac = _normalize_mac(source)
        overrides = self.data["settings"].get("scanner_area_overrides") or {}
        if isinstance(overrides, Mapping):
            for key, area_id in overrides.items():
                key_text = str(key).strip().upper()
                key_mac = _normalize_mac(key)
                if (
                    (key_text == normalized or (mac and key_mac == mac))
                    and str(area_id).strip()
                ):
                    return str(area_id).strip()

        lookup = self._scanner_lookup() if lookup is None else lookup
        for candidate_map, key in (
            (lookup.get("bluetooth_sources", {}), mac),
            (
                lookup.get("bluetooth_source_names", {}),
                "" if mac else normalized,
            ),
            (lookup.get("mac", {}), mac),
            (lookup.get("identifiers", {}), normalized),
            (lookup.get("device_ids", {}), normalized),
            (lookup.get("config_entries", {}), normalized),
        ):
            if not key:
                continue
            if key in candidate_map:
                area_id = candidate_map.get(key)
                return str(area_id) if area_id else ""
        return ""

    # ------------------------------------------------------------------
    # Home Assistant Private BLE Device identity resolution
    # ------------------------------------------------------------------
    def _clear_private_ble_cache(self) -> None:
        self._private_ble_identities = {}
        self._private_ble_address_map = {}
        self._private_ble_known_addresses = {}
        self._private_ble_last_refresh_ts = None
        self._private_ble_last_ondemand_refresh_ts = None

    def _remember_private_ble_address(self, key: str, address: Any) -> None:
        """Track recent raw addresses observed for a canonical identity."""
        if not key:
            return
        mac = _normalize_mac(address)
        if not mac:
            return
        known = self._private_ble_known_addresses.setdefault(key, [])
        if mac in known:
            known.remove(mac)
        known.append(mac)
        if len(known) > _PRIVATE_BLE_KNOWN_ADDRESSES_CAP:
            del known[: len(known) - _PRIVATE_BLE_KNOWN_ADDRESSES_CAP]

    def _clear_raw_ble_caches_for_addresses(self, raw_addresses: set[str]) -> None:
        """Drop raw-address dedupe/service-info cache entries (keep callbacks)."""
        if not raw_addresses:
            return
        for address in list(self._last_ble_ad):
            if address in raw_addresses or _normalize_mac(address) in raw_addresses:
                self._last_ble_ad.pop(address, None)
        for address in list(self._ble_service_info_cache):
            if address in raw_addresses or _normalize_mac(address) in raw_addresses:
                self._ble_service_info_cache.pop(address, None)

    def _cleanup_removed_private_ble_identities(
        self, new_identities: Mapping[str, Any]
    ) -> None:
        """Remove canonical/raw-fallback records for deleted private BLE entries."""
        new_keys = set(new_identities)
        removed_keys = [
            key for key in list(self._private_ble_identities) if key not in new_keys
        ]
        if not removed_keys:
            return
        changed = False
        raw_addresses: set[str] = set()
        for key in removed_keys:
            old_identity = self._private_ble_identities.get(key) or {}
            raw_addresses.update(self._private_ble_known_addresses.get(key, []))
            current = old_identity.get("current_address")
            mac = _normalize_mac(current)
            if mac:
                raw_addresses.add(mac)
            self._private_ble_known_addresses.pop(key, None)
            self._last_ble_ad.pop(key, None)
            if self.ble.remove_device(key):
                changed = True
        if raw_addresses:
            for raw_key in list(self.ble.devices):
                mac = _normalize_mac(raw_key)
                if mac and mac in raw_addresses:
                    if self.ble.remove_device(raw_key):
                        changed = True
            self._clear_raw_ble_caches_for_addresses(raw_addresses)
        if changed:
            self._ble_dirty = True

    def _reconcile_private_ble_raw_records(
        self, identities: Mapping[str, Mapping[str, Any]] | None = None
    ) -> bool:
        """Migrate/remove raw-address fallback records for Private BLE devices."""
        active_identities = (
            self._private_ble_identities if identities is None else identities
        )
        if not active_identities:
            return False
        owners: dict[str, set[str]] = {}
        for key, identity in active_identities.items():
            current = _normalize_mac(identity.get("current_address"))
            if current:
                owners.setdefault(current, set()).add(key)
            for mac in self._private_ble_known_addresses.get(key, []):
                owners.setdefault(mac, set()).add(key)
        unique_owners = {
            mac: next(iter(keys))
            for mac, keys in owners.items()
            if len(keys) == 1
        }
        if not unique_owners:
            return False
        changed = False
        for raw_key in list(self.ble.devices):
            mac = _normalize_mac(raw_key)
            if not mac:
                continue
            canonical = unique_owners.get(mac)
            if not canonical or raw_key.upper() == canonical.upper():
                continue
            identity = active_identities.get(canonical)
            if identity is None:
                continue
            if self.ble.migrate_device(
                raw_key,
                canonical,
                name=identity.get("name"),
                current_address=identity.get("current_address") or mac,
                identity_type=_PRIVATE_BLE_IDENTITY_TYPE,
            ):
                changed = True
                self._clear_raw_ble_caches_for_addresses({mac})
        if changed:
            self._ble_dirty = True
        return changed

    def _iter_registry_items(self, registry: Any, *attrs: str):
        """Yield ``(key, value)`` registry entries without deprecated probes.

        HA 2026.10 registry views are iterable but not ``Mapping``; probing
        ``.items``/``.values`` triggers deprecation reporting. Mapping fakes
        (tests/older HA) use ``items()``; other iterables are walked directly
        and keys derived from the entry itself.
        """
        if registry is None:
            return
        for attr in attrs:
            container = getattr(registry, attr, None)
            if container is None:
                continue
            if isinstance(container, Mapping):
                for key, value in container.items():
                    yield key, value
                return
            try:
                iterator = iter(container)
            except TypeError:
                continue
            for value in iterator:
                key = _field(value, "id") or _field(value, "entity_id")
                yield key, value
            return

    def _registry_items(self, registry: Any, *attrs: str) -> list[tuple[Any, Any]]:
        return list(self._iter_registry_items(registry, *attrs))

    def _private_ble_registry_entries(self) -> list[Any] | None:
        """Return private BLE entries, or None when the API result is unreliable.

        An authoritative empty list means no entries are configured; API
        failures/missing APIs/malformed results return None so callers do not
        mistake a transient error for removal of every entry.
        """
        config_entries = getattr(self.hass, "config_entries", None)
        async_entries = (
            getattr(config_entries, "async_entries", None)
            if config_entries is not None
            else None
        )
        if not callable(async_entries):
            return None
        try:
            entries = async_entries(_PRIVATE_BLE_DOMAIN)
        except TypeError:
            try:
                entries = async_entries(domain=_PRIVATE_BLE_DOMAIN)
            except Exception as err:
                _LOGGER.debug("Could not read private BLE entries: %s", err)
                return None
        except Exception as err:
            _LOGGER.debug("Could not read private BLE entries: %s", err)
            return None
        if entries is None or isinstance(entries, (str, bytes, Mapping)):
            return None
        try:
            result = list(entries)
        except Exception:
            return None
        result.sort(key=lambda entry: str(_field(entry, "entry_id") or ""))
        return result[:_PRIVATE_BLE_MAX_ENTRIES]

    def _private_ble_state_address(self, entity_id: str | None) -> str | None:
        if not isinstance(entity_id, str) or not entity_id:
            return None
        try:
            state = self.hass.states.get(entity_id)
        except Exception:  # pragma: no cover - defensive
            return None
        if state is None:
            return None
        state_value = _field(state, "state")
        if isinstance(state_value, str) and state_value.strip().lower() in {
            "unavailable",
            "unknown",
            "",
        }:
            return None
        attributes = _field(state, "attributes")
        if not isinstance(attributes, Mapping):
            return None
        return _normalize_mac(attributes.get("current_address")) or None

    def _private_ble_name(
        self, entry: Any, device: Any, irk: str
    ) -> str:
        name_by_user = _field(device, "name_by_user")
        if isinstance(name_by_user, str) and name_by_user.strip():
            return name_by_user.strip()
        title = _field(entry, "title")
        if isinstance(title, str) and title.strip() and not _is_generic_private_ble_name(title):
            return title.strip()
        device_name = _field(device, "name")
        if (
            isinstance(device_name, str)
            and device_name.strip()
            and not _is_generic_private_ble_name(device_name)
        ):
            return device_name.strip()
        return f"Private BLE {irk[:6]}"

    def _refresh_private_ble_map(
        self, now: float | None = None, *, force: bool = False
    ) -> None:
        """Rebuild raw-address -> canonical Private BLE identity mapping.

        Cached for a short TTL so advertisement bursts do not repeatedly read
        the config/device/entity registries. Also propagates identity name and
        current-address changes to already stored BLE device records and
        reconciles raw-address fallback records.
        """
        now_ts = time.time() if now is None else now
        last = self._private_ble_last_refresh_ts
        if (
            not force
            and last is not None
            and now_ts - last < _PRIVATE_BLE_REFRESH_TTL_SECONDS
        ):
            return
        self._private_ble_last_refresh_ts = now_ts
        if not force and self._bluetooth is None and not self._ble_available:
            return

        entries = self._private_ble_registry_entries()
        if entries is None:
            # Transient config-entry API failure: keep existing identities,
            # records, and mappings untouched until a later refresh succeeds.
            return
        valid_entries: list[tuple[Any, str]] = []
        seen_irks: set[str] = set()
        for entry in entries:
            data = _field(entry, "data") or {}
            if not isinstance(data, Mapping):
                continue
            irk = _normalize_irk(data.get("irk"))
            if not irk or irk in seen_irks:
                continue
            seen_irks.add(irk)
            valid_entries.append((entry, irk))
            if len(valid_entries) >= _PRIVATE_BLE_MAX_ENTRIES:
                break

        if not valid_entries:
            # No configured Private BLE Devices: avoid reading the device and
            # entity registries entirely, but clean up any removed entries.
            self._cleanup_removed_private_ble_identities({})
            self._private_ble_identities = {}
            self._private_ble_address_map = {}
            return

        try:
            entity_registry = er.async_get(self.hass)
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.debug("Could not read entity registry for private BLE: %s", err)
            return
        if entity_registry is None:
            _LOGGER.debug("Entity registry unavailable for private BLE")
            return
        try:
            device_registry = dr.async_get(self.hass)
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.debug("Could not read device registry for private BLE: %s", err)
            return
        if device_registry is None:
            _LOGGER.debug("Device registry unavailable for private BLE")
            return

        try:
            device_items: list[tuple[str, Any]] = []
            for key, device in self._iter_registry_items(
                device_registry, "devices", "_devices"
            ):
                device_id = _field(device, "id") or key
                device_items.append((str(device_id) if device_id else "", device))
            device_items.sort(key=lambda item: item[0])

            device_by_irk: dict[str, tuple[str | None, Any]] = {}
            device_by_entry: dict[str, tuple[str | None, Any]] = {}
            for device_id, device in device_items:
                identifiers = _field(device, "identifiers") or ()
                try:
                    for identifier in identifiers:
                        try:
                            ident_domain, ident_value = identifier
                        except (TypeError, ValueError):
                            continue
                        if str(ident_domain).strip().lower() != _PRIVATE_BLE_DOMAIN:
                            continue
                        normalized = _normalize_irk(ident_value)
                        if normalized:
                            device_by_irk.setdefault(
                                normalized, (device_id or None, device)
                            )
                except TypeError:
                    pass
                for entry_id in _device_config_entry_ids(device):
                    if entry_id:
                        device_by_entry.setdefault(
                            str(entry_id), (device_id or None, device)
                        )

            entity_by_entry: dict[str, set[str]] = {}
            entity_by_device: dict[str, set[str]] = {}
            for mapping_key, record in self._iter_registry_items(
                entity_registry, "entities", "_entities"
            ):
                entity_id = _field(record, "entity_id") or mapping_key
                if not isinstance(entity_id, str) or not entity_id:
                    continue
                domain = _field(record, "domain")
                if not domain:
                    domain = entity_id.split(".", 1)[0]
                if str(domain) != "device_tracker":
                    continue
                config_entry_id = _field(record, "config_entry_id")
                if config_entry_id:
                    entity_by_entry.setdefault(
                        str(config_entry_id), set()
                    ).add(entity_id)
                device_id = _field(record, "device_id")
                if device_id:
                    entity_by_device.setdefault(str(device_id), set()).add(entity_id)
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.debug("Could not read registries for private BLE: %s", err)
            return

        def _match_device(entry_id: str | None, irk: str) -> tuple[str | None, Any]:
            matched = device_by_irk.get(irk)
            if matched is None and entry_id:
                matched = device_by_entry.get(entry_id)
            if matched is None:
                return None, None
            return matched

        def _match_entity(
            entry_id: str | None, device_id: str | None
        ) -> tuple[str | None, str | None]:
            preferred = (
                entity_by_entry.get(str(entry_id), set()) if entry_id else set()
            )
            secondary = (
                entity_by_device.get(str(device_id), set()) if device_id else set()
            )
            candidates = sorted(preferred) + sorted(secondary - preferred)
            if not candidates:
                return None, None
            first_address: str | None = None
            for entity_id in candidates:
                address = self._private_ble_state_address(entity_id)
                if entity_id == candidates[0]:
                    first_address = address
                if address:
                    return entity_id, address
            return candidates[0], first_address

        identities: dict[str, dict[str, Any]] = {}
        address_candidates: dict[str, set[str]] = {}
        for entry, irk in valid_entries:
            key = _private_ble_key(irk)
            if key in identities:
                continue
            entry_id_raw = _field(entry, "entry_id")
            entry_id = str(entry_id_raw) if entry_id_raw else None
            device_id, device = _match_device(entry_id, irk)
            entity_id, current_address = _match_entity(entry_id, device_id)
            identity = {
                "key": key,
                "name": self._private_ble_name(entry, device, irk),
                "irk": irk,
                "entity_id": entity_id,
                "current_address": current_address,
            }
            identities[key] = identity
            if current_address:
                self._remember_private_ble_address(key, current_address)
                address_candidates.setdefault(current_address, set()).add(key)

        address_map = {
            address: next(iter(keys))
            for address, keys in address_candidates.items()
            if len(keys) == 1
        }

        for key, identity in identities.items():
            changed = self.ble.update_identity(
                key,
                name=identity.get("name"),
                current_address=identity.get("current_address"),
                identity_type=_PRIVATE_BLE_IDENTITY_TYPE,
            )
            if changed:
                self._ble_dirty = True

        self._cleanup_removed_private_ble_identities(identities)
        self._private_ble_identities = identities
        self._private_ble_address_map = address_map
        self._reconcile_private_ble_raw_records(identities)

    def _resolve_private_ble_identity(
        self, address: str, now: float | None = None
    ) -> dict[str, Any] | None:
        mac = _normalize_mac(address)
        if not mac:
            return None
        now_ts = time.time() if now is None else now
        refreshed_by_ttl = False
        last = self._private_ble_last_refresh_ts
        if last is None or now_ts - last >= _PRIVATE_BLE_REFRESH_TTL_SECONDS:
            self._refresh_private_ble_map(now_ts)
            refreshed_by_ttl = True
        key = self._private_ble_address_map.get(mac)
        if key:
            return self._private_ble_identities.get(key)
        # Unmapped advertisement (for example a newly rotated private address):
        # allow a throttled forced refresh so new/rotated identities resolve
        # without waiting for the next periodic tick or full TTL.
        last_ondemand = self._private_ble_last_ondemand_refresh_ts
        if not refreshed_by_ttl and (
            last_ondemand is None
            or now_ts - last_ondemand >= _PRIVATE_BLE_ONDEMAND_REFRESH_TTL_SECONDS
        ):
            self._private_ble_last_ondemand_refresh_ts = now_ts
            self._refresh_private_ble_map(now_ts, force=True)
            key = self._private_ble_address_map.get(mac)
            if key:
                return self._private_ble_identities.get(key)
        if self._private_ble_last_ondemand_refresh_ts is None:
            self._private_ble_last_ondemand_refresh_ts = now_ts
        return None

    # ------------------------------------------------------------------
    # BLE ingest (Home Assistant Bluetooth)
    # ------------------------------------------------------------------
    def _setup_bluetooth(self) -> None:
        """Subscribe to HA Bluetooth when the required 2026.10+ API exists."""
        self._stop_bluetooth()
        advertise_api = getattr(
            bluetooth_component, "async_register_advertisement_callback", None
        )
        if not callable(advertise_api):
            self._ble_available = False
            self._ble_error = (
                "Home Assistant 2026.10+ is required: "
                "bluetooth.async_register_advertisement_callback is unavailable"
            )
            _LOGGER.error(
                "PRISM BLE presence disabled: %s", self._ble_error
            )
            return
        try:
            scanning_mode = bluetooth_component.BluetoothScanningMode.PASSIVE
            self._bluetooth = bluetooth_component
            self._ble_discovery_unsub = bluetooth_component.async_register_callback(
                self.hass,
                self._handle_ble_discovery,
                {"connectable": False},
                scanning_mode,
            )
            self._ble_available = True
            self._ble_error = None
            # Refresh Private BLE identities only once BLE is confirmed active,
            # before startup/known-device reconcile so initial advertisements
            # resolve to canonical identities immediately.
            self._refresh_private_ble_map(time.time(), force=True)
            self._reconcile_known_ble_devices()
            self._last_ble_reconcile_ts = time.time()
            _LOGGER.debug("PRISM subscribed to Home Assistant Bluetooth advertisements")
        except Exception as err:  # pragma: no cover - Bluetooth may be absent
            self._bluetooth = None
            self._ble_available = False
            self._ble_error = f"Could not subscribe to Bluetooth: {err}"
            _LOGGER.warning("PRISM could not subscribe to Bluetooth: %s", err)

    def _reconcile_known_ble_devices(self) -> None:
        """Register callbacks for scanners' already-known non-connectable devices."""
        if self._bluetooth is None:
            return
        discovered = getattr(
            self._bluetooth, "async_discovered_service_info", None
        )
        if not callable(discovered):
            return
        try:
            try:
                infos = discovered(self.hass, connectable=False)
            except TypeError:
                infos = discovered(self.hass)
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.debug("Could not reconcile Bluetooth devices: %s", err)
            return
        for info in infos or []:
            self._handle_ble_discovery(info)

    def _stop_bluetooth(self) -> None:
        if self._ble_discovery_unsub is not None:
            _safe_unsub(self._ble_discovery_unsub)
            self._ble_discovery_unsub = None
        for unsub in list(self._ble_adv_unsubs.values()):
            _safe_unsub(unsub)
        self._ble_adv_unsubs.clear()
        self._last_ble_ad.clear()
        self._ble_adv_retry_after.clear()
        self._ble_adv_last_used.clear()
        self._ble_adv_failure_logged = False
        self._ble_service_info_cache.clear()
        self._last_ble_reconcile_ts = 0.0
        self._ble_available = False
        self._ble_error = None
        self._bluetooth = None
        self._clear_private_ble_cache()

    def _prune_ble_adv_aux_maps(self, now: float) -> None:
        """Drop stale/bounded BLE retry, last-used, and dedupe bookkeeping."""
        # Dedupe entries are only useful within the short dedupe window; bound
        # and age them directly alongside the other auxiliary maps.
        self._last_ble_ad = {
            address: entry
            for address, entry in self._last_ble_ad.items()
            if isinstance(entry, tuple)
            and len(entry) == 2
            and (now - entry[1]) < _BLE_ADV_DEDUPE_SECONDS
        }
        if len(self._last_ble_ad) > _BLE_ADV_AUX_CAP:
            kept_dedupe = sorted(
                self._last_ble_ad.items(),
                key=lambda item: item[1][1],
                reverse=True,
            )[:_BLE_ADV_AUX_CAP]
            self._last_ble_ad = dict(kept_dedupe)

        self._ble_adv_retry_after = {
            address: retry_at
            for address, retry_at in self._ble_adv_retry_after.items()
            if retry_at > now
        }
        if len(self._ble_adv_retry_after) > _BLE_ADV_AUX_CAP:
            # Keep the soonest retries; evicted addresses simply retry on
            # their next discovery callback.
            kept = sorted(
                self._ble_adv_retry_after.items(), key=lambda item: item[1]
            )[:_BLE_ADV_AUX_CAP]
            self._ble_adv_retry_after = dict(kept)

        # Only addresses with a currently registered callback need LRU order.
        self._ble_adv_last_used = {
            address: used_at
            for address, used_at in self._ble_adv_last_used.items()
            if address in self._ble_adv_unsubs
        }
        if len(self._ble_adv_last_used) > _BLE_ADV_AUX_CAP:
            kept_used = sorted(
                self._ble_adv_last_used.items(),
                key=lambda item: item[1],
                reverse=True,
            )[:_BLE_ADV_AUX_CAP]
            self._ble_adv_last_used = dict(kept_used)

    def _enforce_ble_adv_subscription_cap(self) -> None:
        if len(self._ble_adv_unsubs) <= _BLE_ADV_SUBSCRIPTION_CAP:
            return
        active = set(self.ble.devices)
        candidates = sorted(
            self._ble_adv_unsubs,
            key=lambda addr: (
                addr in active,
                self._ble_adv_last_used.get(addr, 0.0),
                addr,
            ),
        )
        for address in candidates:
            if len(self._ble_adv_unsubs) <= _BLE_ADV_SUBSCRIPTION_CAP:
                break
            unsub = self._ble_adv_unsubs.pop(address, None)
            if unsub is not None:
                _safe_unsub(unsub)
            self._ble_adv_last_used.pop(address, None)
            self._ble_adv_retry_after.pop(address, None)
            self._last_ble_ad.pop(address, None)
            _LOGGER.debug(
                "Evicted oldest BLE advertisement subscription for %s", address
            )

    def _cache_ble_service_info(self, address: str | None, info: Any) -> None:
        if info is None or not isinstance(address, str) or not address:
            return
        key = address.strip().upper()
        if not key:
            return
        self._ble_service_info_cache.pop(key, None)
        self._ble_service_info_cache[key] = info
        while len(self._ble_service_info_cache) > _BLE_ADV_AUX_CAP:
            oldest = next(iter(self._ble_service_info_cache))
            self._ble_service_info_cache.pop(oldest, None)

    def _latest_ble_service_info(self, address: str) -> Any | None:
        if self._bluetooth is not None:
            last_api = getattr(self._bluetooth, "async_last_service_info", None)
            if callable(last_api):
                calls = (
                    ((self.hass, address, False), {}),
                    ((self.hass, address), {}),
                    ((self.hass,), {"address": address, "connectable": False}),
                    ((self.hass, address), {"connectable": False}),
                )
                for args, kwargs in calls:
                    try:
                        info = last_api(*args, **kwargs)
                    except TypeError:
                        continue
                    except Exception:  # pragma: no cover - defensive
                        _LOGGER.debug(
                            "Bluetooth async_last_service_info failed",
                            exc_info=True,
                        )
                        break
                    if info is not None:
                        return info
        return self._ble_service_info_cache.get(address)

    def _retry_ble_address(self, address: str, now: float) -> bool:
        """Attempt a due per-address subscription retry during the tick."""
        if address in self._ble_adv_unsubs:
            self._ble_adv_retry_after.pop(address, None)
            return True
        if self._bluetooth is None:
            return False
        unsub = self._register_address_adv_callback(address)
        if unsub is _NO_MATCH:
            self._ble_adv_retry_after[address] = now + _BLE_ADV_RETRY_SECONDS
            return False
        self._ble_adv_unsubs[address] = unsub
        self._ble_adv_last_used[address] = now
        self._ble_adv_retry_after.pop(address, None)
        self._enforce_ble_adv_subscription_cap()
        info = self._latest_ble_service_info(address)
        if info is not None:
            self._record_ble_service_info(info, fallback_address=address)
        return True

    def _reconcile_ble_tick(self, now: float) -> None:
        """Retry due per-address subscriptions and periodically replay known ads."""
        if self._bluetooth is None or not self._ble_available:
            return
        due = sorted(
            address
            for address, retry_at in list(self._ble_adv_retry_after.items())
            if retry_at <= now
        )
        for address in due:
            self._retry_ble_address(address, now)
        if now - self._last_ble_reconcile_ts >= _BLE_RECONCILE_INTERVAL_SECONDS:
            self._last_ble_reconcile_ts = now
            self._reconcile_known_ble_devices()

    def _extract_advertisement(
        self,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        default_address: str | None = None,
    ) -> Any | None:
        candidates = list(args) + list(kwargs.values())

        for candidate in candidates:
            address = getattr(candidate, "address", None)
            if isinstance(address, str) and address and (
                hasattr(candidate, "rssi")
                or hasattr(candidate, "source")
                or hasattr(candidate, "device")
            ):
                return candidate

        for candidate in candidates:
            advertisement = getattr(candidate, "advertisement", None)
            if advertisement is not None and getattr(advertisement, "rssi", None) is not None:
                address = (
                    getattr(candidate, "address", None)
                    or getattr(advertisement, "address", None)
                    or default_address
                )
                if address:
                    return SimpleNamespace(
                        address=address,
                        name=getattr(candidate, "name", None),
                        rssi=getattr(advertisement, "rssi", None),
                        source=getattr(candidate, "source", None),
                    )

        address = default_address
        for candidate in candidates:
            if isinstance(candidate, str) and candidate.strip():
                address = candidate.strip()
        for candidate in candidates:
            if hasattr(candidate, "rssi"):
                return SimpleNamespace(
                    address=getattr(candidate, "address", None) or address,
                    name=getattr(candidate, "name", None),
                    rssi=getattr(candidate, "rssi", None),
                    source=getattr(candidate, "source", None),
                )
        return None

    def _info_address(self, info: Any) -> str | None:
        address = getattr(info, "address", None)
        if isinstance(address, str) and address.strip():
            return address.strip().upper()
        return None

    def _record_ble_service_info(
        self, info: Any, fallback_address: str | None = None
    ) -> None:
        if self._stopped or info is None:
            return
        address = getattr(info, "address", None) or fallback_address
        if not isinstance(address, str) or not address.strip():
            return
        address_key = address.strip().upper()
        rssi = getattr(info, "rssi", None)
        name = getattr(info, "name", None)
        if not name:
            device = getattr(info, "device", None)
            name = getattr(device, "name", None) if device is not None else None
        source = getattr(info, "source", None) or "unknown"
        if not isinstance(source, str):
            source = str(source)

        now = time.time()
        try:
            signature = (float(rssi), source)
        except (TypeError, ValueError):
            return
        previous = self._last_ble_ad.get(address_key)
        if (
            previous is not None
            and previous[0] == signature
            and now - previous[1] < _BLE_ADV_DEDUPE_SECONDS
        ):
            return
        self._ble_adv_last_used[address_key] = now
        if (
            len(self._ble_adv_last_used) > _BLE_ADV_AUX_CAP
            or len(self._ble_adv_retry_after) > _BLE_ADV_AUX_CAP
        ):
            self._prune_ble_adv_aux_maps(now)

        store_address = address_key
        store_name = name
        current_address: str | None = None
        identity_type: str | None = None
        identity = self._resolve_private_ble_identity(address_key, now)
        if identity is not None:
            store_address = str(identity.get("key") or address_key)
            identity_name = identity.get("name")
            if isinstance(identity_name, str) and identity_name.strip():
                store_name = identity_name.strip()
            raw_mac = _normalize_mac(address_key)
            current_address = raw_mac or identity.get("current_address")
            identity_type = _PRIVATE_BLE_IDENTITY_TYPE
            if raw_mac:
                self._remember_private_ble_address(store_address, raw_mac)
            # Migrate/remove any raw-address fallback record before recording
            # so raw sightings are preserved and duplicates disappear.
            self._reconcile_private_ble_raw_records()

        # Record dedupe state after reconciliation so the just-seen raw
        # address is not cleared by stale raw cache cleanup.
        self._last_ble_ad[address_key] = (signature, now)

        if self.ble.record(
            store_address,
            store_name,
            rssi,
            source,
            now,
            current_address=current_address,
            identity_type=identity_type,
        ):
            self._ble_dirty = True

    @callback
    def _handle_ble_discovery(self, service_info: Any, change: Any = None) -> None:
        """HA Bluetooth discovery callback for non-connectable advertisements."""
        del change
        if self._stopped or self._bluetooth is None:
            return
        address = self._info_address(service_info)
        if address is None:
            return

        self._cache_ble_service_info(address, service_info)
        # Per-address callback already handles every advertisement for this
        # address; discovery callback data would duplicate it.
        if address in self._ble_adv_unsubs:
            return

        now = time.time()
        retry_after = self._ble_adv_retry_after.get(address, 0.0)
        if now >= retry_after:
            unsub = self._register_address_adv_callback(address)
            if unsub is not _NO_MATCH:
                self._ble_adv_unsubs[address] = unsub
                self._ble_adv_last_used[address] = now
                self._ble_adv_retry_after.pop(address, None)
                self._record_ble_service_info(service_info)
                self._enforce_ble_adv_subscription_cap()
                return
            # Per-address failure is scoped to this address; retry later and
            # keep recording discovery events meanwhile.
            self._ble_adv_retry_after[address] = now + _BLE_ADV_RETRY_SECONDS
            if not self._ble_adv_failure_logged:
                self._ble_adv_failure_logged = True
                _LOGGER.warning(
                    "PRISM could not register per-address BLE advertisement "
                    "callback; will retry and use discovery callbacks meanwhile"
                )

        self._record_ble_service_info(service_info)

    def _invoke_api_with_bind(
        self,
        api: Callable[..., Any],
        calls: list[tuple[tuple[Any, ...], dict[str, Any]]],
    ) -> Any:
        """Try candidate call signatures using inspect.bind when possible.

        Returns a callable unsubscribe function on success or ``_NO_MATCH``
        on any binding/registration failure (never ``None``).
        """
        try:
            import inspect

            signature = inspect.signature(api)
        except (TypeError, ValueError):
            signature = None

        for args, kwargs in calls:
            if signature is not None:
                try:
                    signature.bind(*args, **kwargs)
                except TypeError:
                    continue
            try:
                result = api(*args, **kwargs)
            except TypeError:
                if signature is not None:
                    _LOGGER.debug("Bluetooth callback API call failed", exc_info=True)
                    return _NO_MATCH
                continue
            except Exception:
                _LOGGER.debug("Bluetooth callback API raised", exc_info=True)
                return _NO_MATCH
            if callable(result):
                return result
            # Successful registration that does not return an unsub callable.
            return lambda: None
        return _NO_MATCH

    def _register_address_adv_callback(self, address: str) -> Any:
        api = getattr(self._bluetooth, "async_register_advertisement_callback", None)
        if api is None:
            return _NO_MATCH

        @callback
        def _forward(*args: Any, **kwargs: Any) -> None:
            self._ble_adv_last_used[address] = time.time()
            info = self._extract_advertisement(args, kwargs, default_address=address)
            if info is not None:
                self._cache_ble_service_info(
                    self._info_address(info) or address, info
                )
            self._record_ble_service_info(info, fallback_address=address)

        # Real HA signature is (hass, callback, address). Prefer keyword args
        # (confirmed by inspect.bind) and fall back to the real positional order
        # and explicit alternative keyword names only when they bind.
        calls = [
            ((self.hass,), {"callback": _forward, "address": address}),
            ((self.hass, _forward, address), {}),
            ((self.hass,), {"listener": _forward, "address": address}),
        ]
        return self._invoke_api_with_bind(api, calls)

    def _enrich_ble_devices(
        self,
        now: float | None = None,
        lookup: Mapping[str, Mapping[str, str | None]] | None = None,
        area_names: Mapping[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        lookup = self._scanner_lookup() if lookup is None else lookup
        area_names = self._area_name_map() if area_names is None else area_names
        devices = self.ble.snapshot(now)
        for device in devices:
            scanners = device.get("scanners") or {}
            area_ids: set[str] = set()
            device_area_names: set[str] = set()
            for source, sighting in scanners.items():
                area_id = self._resolve_scanner_area(source, lookup)
                sighting["area_id"] = area_id or None
                area_name = area_names.get(area_id) if area_id else None
                sighting["area_name"] = area_name
                if area_id:
                    area_ids.add(area_id)
                if area_name:
                    device_area_names.add(area_name)
            device["area_ids"] = sorted(area_ids)
            device["area_names"] = sorted(device_area_names)
        return devices

    def _scanner_entries(
        self,
        lookup: Mapping[str, Mapping[str, str | None]] | None = None,
        area_names: Mapping[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        lookup = self._scanner_lookup() if lookup is None else lookup
        area_names = self._area_name_map() if area_names is None else area_names
        sources = set(self.ble.scanner_sources())
        overrides = self.data["settings"].get("scanner_area_overrides") or {}
        if isinstance(overrides, Mapping):
            sources.update(str(key).strip() for key in overrides if str(key).strip())

        entries = []
        for source in sorted(sources):
            area_id = self._resolve_scanner_area(source, lookup)
            entries.append(
                {
                    "source": source,
                    "area_id": area_id or None,
                    "area_name": area_names.get(area_id) if area_id else None,
                    "mapped": bool(area_id),
                }
            )
        return entries

    def build_ble_payload(self, now: float | None = None) -> dict[str, Any]:
        """Return BLE devices, scanner mapping, and API availability."""
        lookup = self._scanner_lookup()
        area_names = self._area_name_map()
        return {
            "devices": self._enrich_ble_devices(now, lookup, area_names),
            "scanners": self._scanner_entries(lookup, area_names),
            "ble_available": self._ble_available,
            "ble_error": self._ble_error,
        }

    # ------------------------------------------------------------------
    # Radar registry candidates / status
    # ------------------------------------------------------------------
    def _device_area_id(self, device_id: str | None) -> str | None:
        if not device_id:
            return None
        try:
            registry = dr.async_get(self.hass)
            if registry is None:
                return None
            async_get = getattr(registry, "async_get", None)
            device = async_get(device_id) if callable(async_get) else None
            if device is None:
                for key, candidate in self._iter_registry_items(
                    registry, "devices", "_devices"
                ):
                    candidate_id = _field(candidate, "id") or key
                    if candidate_id and str(candidate_id) == str(device_id):
                        device = candidate
                        break
            return _field(device, "area_id")
        except Exception:  # pragma: no cover - defensive
            return None

    def get_radar_candidates(self) -> list[dict[str, Any]]:
        """Detect radar prefixes from entity registry and live states."""
        area_names = self._area_name_map()
        candidates: dict[str, dict[str, Any]] = {}
        registry_entries: dict[str, Any] = {}
        try:
            registry = er.async_get(self.hass)
            for key, entry in self._iter_registry_items(
                registry, "entities", "_entities"
            ):
                entity_id = _field(entry, "entity_id") or key
                if isinstance(entity_id, str) and entity_id:
                    registry_entries[entity_id] = entry
        except Exception as err:  # pragma: no cover - defensive
            _LOGGER.debug("Could not read entity registry: %s", err)

        def _add(entity_id: str) -> None:
            match = _RADAR_ENTITY_RE.match(entity_id)
            if not match:
                return
            prefix = normalize_entity_prefix(match.group(1))
            try:
                target_number = int(match.group(2))
            except ValueError:
                return
            if not prefix:
                return
            candidate = candidates.setdefault(
                prefix,
                {
                    "entity_prefix": prefix,
                    "targets": set(),
                    "entities": set(),
                    "area_id": None,
                },
            )
            candidate["targets"].add(target_number)
            candidate["entities"].add(entity_id)
            if not candidate["area_id"]:
                entry = registry_entries.get(entity_id)
                area_id = _field(entry, "area_id")
                if not area_id and entry is not None:
                    area_id = self._device_area_id(_field(entry, "device_id"))
                if area_id:
                    candidate["area_id"] = str(area_id)

        for entity_id in registry_entries:
            _add(str(entity_id))
        try:
            for entity_id in self.hass.states.async_entity_ids("sensor"):
                _add(str(entity_id))
        except Exception:  # pragma: no cover - older state machine API
            try:
                for state in self.hass.states.async_all("sensor"):
                    _add(str(state.entity_id))
            except Exception:
                pass

        result = []
        for prefix in sorted(candidates):
            candidate = candidates[prefix]
            area_id = candidate["area_id"]
            targets = sorted(candidate["targets"])
            result.append(
                {
                    "entity_prefix": prefix,
                    "targets": targets,
                    "max_target": max(targets) if targets else 0,
                    "entities": sorted(candidate["entities"]),
                    "area_id": area_id,
                    "area_name": area_names.get(area_id) if area_id else None,
                }
            )
        return result

    def get_radar_status(self) -> list[dict[str, Any]]:
        """Return entity/value health for each configured radar sensor."""
        statuses: list[dict[str, Any]] = []
        for room_id, room in sorted(self.data["rooms"].items()):
            for sensor in room.get("sensors", []):
                prefix = normalize_entity_prefix(sensor.get("entity_prefix", ""))
                try:
                    target_count = int(sensor.get("target_count", 3))
                except (TypeError, ValueError):
                    target_count = 3
                target_count = max(1, min(3, target_count))
                expected = radar_entity_ids(prefix, target_count)

                def _state_value(entity_id: str) -> str | None:
                    state = self.hass.states.get(entity_id)
                    return state.state if state is not None else None

                present = [
                    entity_id
                    for entity_id in expected
                    if self.hass.states.get(entity_id) is not None
                ]
                missing = [entity_id for entity_id in expected if entity_id not in present]
                numeric_entities = [
                    entity_id
                    for entity_id in present
                    if parse_ha_float(_state_value(entity_id)) is not None
                ]
                invalid_entities = [
                    entity_id for entity_id in present if entity_id not in numeric_entities
                ]

                valid_targets: list[int] = []
                invalid_targets: list[int] = []
                for target_number in range(1, target_count + 1):
                    x = _state_value(f"sensor.{prefix}_target_{target_number}_x")
                    y = _state_value(f"sensor.{prefix}_target_{target_number}_y")
                    distance = _state_value(
                        f"sensor.{prefix}_target_{target_number}_distance"
                    )
                    if is_valid_target_values(x, y, distance):
                        valid_targets.append(target_number)
                    else:
                        invalid_targets.append(target_number)

                if not expected or not present:
                    status = "missing"
                    complete = False
                elif (
                    not missing
                    and not invalid_entities
                    and not invalid_targets
                    and len(valid_targets) == target_count
                ):
                    status = "ok"
                    complete = True
                elif valid_targets:
                    status = "partial"
                    complete = False
                else:
                    status = "invalid"
                    complete = False

                statuses.append(
                    {
                        "room_id": room_id,
                        "sensor_id": str(sensor.get("id", "")),
                        "entity_prefix": prefix,
                        "expected": expected,
                        "present": present,
                        "missing": missing,
                        "numeric_entities": numeric_entities,
                        "invalid_entities": invalid_entities,
                        "valid_targets": valid_targets,
                        "invalid_targets": invalid_targets,
                        "complete": complete,
                        "status": status,
                    }
                )
        return statuses

    # ------------------------------------------------------------------
    # State / label building and broadcasting
    # ------------------------------------------------------------------
    def build_state_payload(self, now: float | None = None) -> dict[str, Any]:
        """Return current tracking state with profile labels injected."""
        now_ts = time.time() if now is None else now
        base = self.tracking.get_state()
        lookup = self._scanner_lookup()
        area_names = self._area_name_map()
        devices = self._enrich_ble_devices(now_ts, lookup, area_names)
        # Repeated builds at the exact same timestamp (for example bootstrap
        # followed by publish) reuse the same prior memory snapshot so
        # continuity bonuses are not re-applied against freshly updated memory.
        if self._profile_memory_prior_ts != now_ts:
            self._profile_memory_prior = copy.deepcopy(self._profile_memory)
            self._profile_memory_prior_ts = now_ts
        labeled_targets = label_targets(
            base["global_targets"],
            devices,
            self.data["rooms"],
            self.data["profiles"],
            now_ts,
            previous_assignments=self._profile_memory_prior,
        )
        valid_profile_ids = {
            str(profile.get("id"))
            for profile in self.data["profiles"]
            if profile.get("id")
        }
        self._profile_memory = update_profile_memory(
            labeled_targets,
            self._profile_memory,
            now_ts,
            valid_profile_ids=valid_profile_ids,
        )
        return {
            "updated_at": base["updated_at"],
            "config_revision": self._config_revision,
            "observations": base["observations"],
            "global_targets": labeled_targets,
        }

    @staticmethod
    def _stable_number(value: Any, digits: int = 1) -> Any:
        if isinstance(value, bool) or value is None:
            return value
        try:
            number = float(value)
        except (TypeError, ValueError):
            return value
        if number != number:  # NaN
            return "nan"
        return round(number, digits)

    def _stable_state_signature(self, payload: Mapping[str, Any]) -> str:
        """Build a signature from stable content only.

        Excludes volatile timestamps, evidence ages/recency/score/rssi, and
        decaying confidence values so stationary radar snapshots do not
        broadcast every tick while real position/membership/label/config
        changes still do.
        """
        observations: dict[str, Any] = {}
        for observation_id, obs in sorted(
            (payload.get("observations") or {}).items()
        ):
            if not isinstance(obs, Mapping):
                continue
            observations[str(observation_id)] = {
                "id": obs.get("id"),
                "x": self._stable_number(obs.get("x"), 2),
                "y": self._stable_number(obs.get("y"), 2),
                "raw_x": self._stable_number(obs.get("raw_x"), 2),
                "raw_y": self._stable_number(obs.get("raw_y"), 2),
                "source_room": obs.get("source_room"),
                "source_sensor": obs.get("source_sensor"),
                "source_target_id": obs.get("source_target_id"),
                "in_room": obs.get("in_room") or "",
                "valid": bool(obs.get("valid")),
            }

        targets: dict[str, Any] = {}
        for target_id, target in sorted(
            (payload.get("global_targets") or {}).items()
        ):
            if not isinstance(target, Mapping):
                continue
            evidence_descriptors: list[dict[str, Any]] = []
            evidence = target.get("profile_evidence")
            if isinstance(evidence, Mapping):
                for dev in evidence.get("devices") or []:
                    if not isinstance(dev, Mapping):
                        continue
                    evidence_descriptors.append(
                        {
                            "address": dev.get("address"),
                            "device_name": dev.get("device_name"),
                            "identity_type": dev.get("identity_type"),
                            "current_address": dev.get("current_address"),
                            "main": bool(dev.get("main")),
                            "area_id": dev.get("area_id"),
                            "scanner_source": dev.get("scanner_source"),
                        }
                    )
            evidence_descriptors.sort(
                key=lambda item: json.dumps(item, sort_keys=True, default=str)
            )
            targets[str(target_id)] = {
                "id": target.get("id"),
                "x": self._stable_number(target.get("x"), 1),
                "y": self._stable_number(target.get("y"), 1),
                "in_room": target.get("in_room") or "",
                "confidence": self._stable_number(target.get("confidence"), 3),
                "observation_ids": sorted(
                    str(item) for item in (target.get("observation_ids") or [])
                ),
                "profile_id": target.get("profile_id"),
                "profile_name": target.get("profile_name"),
                "profile_color": target.get("profile_color"),
                "evidence_devices": evidence_descriptors,
            }

        return json.dumps(
            {
                "config_revision": payload.get("config_revision"),
                "observations": observations,
                "global_targets": targets,
            },
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )

    def _publish_state(
        self, now: float | None = None, force: bool = False
    ) -> bool:
        if self._stopped:
            return False
        now_ts = time.time() if now is None else now
        payload = self.build_state_payload(now_ts)
        signature = self._stable_state_signature(payload)
        if not force and signature == self._last_state_signature:
            self._latest_state_payload = payload
            return False
        self._last_state_signature = signature
        payload["updated_at"] = now_iso(now_ts)
        self._latest_state_payload = payload
        for listener in list(self._state_listeners):
            try:
                listener(payload)
            except Exception:  # pragma: no cover - broken ws connection
                _LOGGER.debug("PRISM state listener failed", exc_info=True)
        return True

    def _publish_ble(
        self, now: float | None = None, force: bool = False
    ) -> bool:
        if self._stopped:
            return False
        now_ts = time.time() if now is None else now
        payload = self.build_ble_payload(now_ts)
        signature = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        self._latest_ble_payload = payload
        if not force and signature == self._last_ble_signature:
            self._ble_dirty = False
            return False
        self._last_ble_signature = signature
        self._ble_dirty = False
        self._last_ble_publish_ts = now_ts
        for listener in list(self._ble_listeners):
            try:
                listener(payload)
            except Exception:  # pragma: no cover - broken ws connection
                _LOGGER.debug("PRISM BLE listener failed", exc_info=True)
        return True

    async def _async_tick(self, _now: Any = None) -> None:
        if self._stopped:
            return
        now = time.time()
        # Sensors may not emit state_changed for unchanged values (or may stop
        # emitting altogether); refresh snapshots from hass.states every tick
        # so stationary targets stay alive while invalid/unavailable states
        # still clear observations and expire targets.
        self._refresh_all_sensors(now, publish=False)

        self._refresh_private_ble_map(now)
        removed = self.ble.prune(now)
        if removed or self.ble.last_prune_changed:
            self._ble_dirty = True
        # Keep per-address advertisement subscriptions registered across store
        # retention expiry so returning/stationary advertisers keep updating;
        # cap/eviction is handled when registering new addresses.
        removed_raw_addresses: set[str] = set()
        for address in removed:
            self._last_ble_ad.pop(address, None)
            mac = _normalize_mac(address)
            if mac:
                removed_raw_addresses.add(mac)
            if address in self._private_ble_identities:
                # Canonical identity pruned: clean raw-address cache/dedupe
                # entries for all known raw addresses of this identity.
                removed_raw_addresses.update(
                    self._private_ble_known_addresses.get(address, [])
                )
                current = self._private_ble_identities[address].get(
                    "current_address"
                )
                current_mac = _normalize_mac(current)
                if current_mac:
                    removed_raw_addresses.add(current_mac)
        if removed_raw_addresses:
            self._clear_raw_ble_caches_for_addresses(removed_raw_addresses)
        self._reconcile_ble_tick(now)
        self._prune_ble_adv_aux_maps(now)

        self.tracking.tick(now)
        self._publish_state(now)

        if self._ble_dirty and (
            now - self._last_ble_publish_ts >= BLE_BROADCAST_INTERVAL_SECONDS
        ):
            self._publish_ble(now)

    def add_state_listener(
        self, listener: Callable[[dict[str, Any]], None]
    ) -> Callable[[], None]:
        self._state_listeners.add(listener)

        def _remove() -> None:
            self._state_listeners.discard(listener)

        return _remove

    def add_ble_listener(
        self, listener: Callable[[dict[str, Any]], None]
    ) -> Callable[[], None]:
        self._ble_listeners.add(listener)

        def _remove() -> None:
            self._ble_listeners.discard(listener)

        return _remove

    def build_bootstrap(self) -> dict[str, Any]:
        """Return full initial payload for the sidebar panel."""
        now = time.time()
        ble_payload = self.build_ble_payload(now)
        return {
            "version": VERSION,
            "config_revision": self._config_revision,
            "rooms": copy.deepcopy(self.data["rooms"]),
            "profiles": copy.deepcopy(self.data["profiles"]),
            "settings": copy.deepcopy(self.data["settings"]),
            "areas": self.get_areas(),
            "radar_candidates": self.get_radar_candidates(),
            "radar_status": self.get_radar_status(),
            "scanners": ble_payload["scanners"],
            "ble_available": ble_payload.get("ble_available", self._ble_available),
            "ble_error": ble_payload.get("ble_error", self._ble_error),
            "state": self.build_state_payload(now),
            "ble_devices": ble_payload["devices"],
        }

    # ------------------------------------------------------------------
    # WebSocket save operations
    # ------------------------------------------------------------------
    def _bump_config_revision(self) -> None:
        self._config_revision += 1
        runtime = self.hass.data.get(DOMAIN)
        if isinstance(runtime, dict):
            runtime["config_revision"] = self._config_revision

    def _validate_scanner_overrides(self, settings: Mapping[str, Any]) -> None:
        overrides = settings.get("scanner_area_overrides") or {}
        if not overrides:
            return
        area_ids = {area["id"] for area in self.get_areas(force=True)}
        for key, area_id in overrides.items():
            if area_id not in area_ids:
                raise ValueError(
                    f"scanner_area_overrides[{str(key)!r}] references unknown "
                    f"HA Area {str(area_id)!r}"
                )

    async def _async_persist_snapshot(self, snapshot: Mapping[str, Any]) -> None:
        await self._store.async_save(copy.deepcopy(dict(snapshot)))

    async def async_save_rooms(self, rooms_raw: Any) -> dict[str, Any]:
        async with self._save_lock:
            rooms = validate_rooms(rooms_raw)
            await self._async_persist_snapshot(
                {
                    "rooms": rooms,
                    "profiles": self.data["profiles"],
                    "settings": self.data["settings"],
                }
            )
            self.data["rooms"] = rooms
            self._bump_config_revision()
            now = time.time()
            self._rebuild_radar_subscriptions()
            self._refresh_all_sensors(now, publish=False)
            self._publish_state(now)
            return copy.deepcopy(rooms)

    @staticmethod
    def _profile_device_signatures(
        profiles: Any,
    ) -> dict[str, tuple[tuple[str, bool], ...]]:
        signatures: dict[str, tuple[tuple[str, bool], ...]] = {}
        if not isinstance(profiles, list):
            return signatures
        for profile in profiles:
            if not isinstance(profile, Mapping):
                continue
            profile_id = str(profile.get("id") or "")
            if not profile_id:
                continue
            devices = profile.get("devices") or []
            entries = []
            if isinstance(devices, (list, tuple)):
                for device in devices:
                    if not isinstance(device, Mapping):
                        continue
                    entries.append(
                        (
                            str(device.get("address", "")).strip().upper(),
                            bool(device.get("main")),
                        )
                    )
            signatures[profile_id] = tuple(sorted(entries))
        return signatures

    async def async_save_profiles(self, profiles_raw: Any) -> list[dict[str, Any]]:
        async with self._save_lock:
            old_signatures = self._profile_device_signatures(self.data["profiles"])
            profiles = validate_profiles(profiles_raw)
            await self._async_persist_snapshot(
                {
                    "rooms": self.data["rooms"],
                    "profiles": profiles,
                    "settings": self.data["settings"],
                }
            )
            self.data["profiles"] = profiles
            new_signatures = self._profile_device_signatures(profiles)
            for profile_id in list(self._profile_memory):
                if new_signatures.get(profile_id) != old_signatures.get(profile_id):
                    self._profile_memory.pop(profile_id, None)
            self._profile_memory_prior = copy.deepcopy(self._profile_memory)
            self._profile_memory_prior_ts = None
            self._bump_config_revision()
            self._publish_state(time.time())
            return copy.deepcopy(profiles)

    async def async_save_settings(self, settings_raw: Any) -> dict[str, Any]:
        async with self._save_lock:
            settings = normalize_settings(
                settings_raw, existing=self.data["settings"]
            )
            self._validate_scanner_overrides(settings)
            await self._async_persist_snapshot(
                {
                    "rooms": self.data["rooms"],
                    "profiles": self.data["profiles"],
                    "settings": settings,
                }
            )
            self.data["settings"] = settings
            self._bump_config_revision()
            self._invalidate_registry_caches()
            self.ble.update_settings(
                min_rssi=float(settings["ble_min_rssi"]),
                retention_seconds=float(settings["ble_retention_seconds"]),
                min_seen=int(settings["ble_min_seen"]),
            )
            now = time.time()
            self.ble.prune(now)
            # Always recompute/publish BLE payload: area overrides and filter
            # settings can change the payload even when prune removed nothing.
            self._publish_ble(now)
            self._publish_state(now)
            return copy.deepcopy(settings)

    def get_latest_state_payload(self) -> dict[str, Any]:
        return self._latest_state_payload or self.build_state_payload()

    def get_latest_ble_payload(self) -> dict[str, Any]:
        return self._latest_ble_payload or self.build_ble_payload()
