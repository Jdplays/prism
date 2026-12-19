"""Validation and normalization for persisted PRISM configuration."""

from __future__ import annotations

import copy
import math
import re
from collections.abc import Mapping
from typing import Any

from .radar import normalize_entity_prefix

_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_PREFIX_RE = re.compile(r"^[a-z0-9_]+$")

MAX_COORDINATE_MM = 1_000_000.0
MAX_ROTATION_DEGREES = 3600.0
MAX_ROOM_ID_LENGTH = 255
MAX_ROOM_NAME_LENGTH = 200
MAX_POLYGON_POINTS = 1000
MAX_SENSORS_PER_ROOM = 50
MAX_SENSOR_ID_LENGTH = 100
MAX_ENTITY_PREFIX_LENGTH = 150
MAX_PROFILE_ID_LENGTH = 100
MAX_PROFILE_NAME_LENGTH = 100
MAX_DEVICE_ADDRESS_LENGTH = 64
MAX_DEVICE_NAME_LENGTH = 200
MAX_TOPIC_PREFIX_LENGTH = 200
MAX_OVERRIDE_ENTRIES = 500
MAX_OVERRIDE_KEY_LENGTH = 255
MAX_OVERRIDE_VALUE_LENGTH = 100

DEFAULT_SETTINGS: dict[str, Any] = {
    "mqtt_output_enabled": False,
    "mqtt_topic_prefix": "prism",
    "ble_min_rssi": -90,
    "ble_retention_seconds": 300,
    "ble_min_seen": 2,
    "scanner_area_overrides": {},
}


def default_settings() -> dict[str, Any]:
    """Return a fresh copy of default settings."""
    return copy.deepcopy(DEFAULT_SETTINGS)


def _finite_number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field} must be a finite number")
    return number


def _bounded_coordinate(value: Any, field: str) -> float:
    number = _finite_number(value, field)
    if abs(number) > MAX_COORDINATE_MM:
        raise ValueError(
            f"{field} must be between -{int(MAX_COORDINATE_MM)} and "
            f"{int(MAX_COORDINATE_MM)} mm"
        )
    return number


def _bounded_rotation(value: Any, field: str) -> float:
    number = _finite_number(value, field)
    if abs(number) > MAX_ROTATION_DEGREES:
        raise ValueError(
            f"{field} must be between -{int(MAX_ROTATION_DEGREES)} and "
            f"{int(MAX_ROTATION_DEGREES)} degrees"
        )
    return number


def _checked_string(
    value: Any, field: str, *, required: bool, max_length: int
) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    text = value.strip()
    if required and not text:
        raise ValueError(f"{field} is required")
    if len(text) > max_length:
        raise ValueError(f"{field} must be at most {max_length} characters")
    return text


def _int_in_range(value: Any, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be an integer")
    if isinstance(value, int):
        number = value
    elif isinstance(value, float) and value.is_integer():
        number = int(value)
    else:
        raise ValueError(f"{field} must be an integer")
    if number < minimum or number > maximum:
        raise ValueError(f"{field} must be between {minimum} and {maximum}")
    return number


def normalize_settings(
    raw: Mapping[str, Any] | None, existing: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Validate and normalize settings, preserving unspecified existing values."""
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise ValueError("settings must be an object")

    base = default_settings()
    if existing:
        for key in base:
            if key in existing:
                base[key] = copy.deepcopy(existing[key])

    allowed = set(DEFAULT_SETTINGS)
    unknown = set(raw) - allowed
    if unknown:
        raise ValueError(f"unknown setting(s): {', '.join(sorted(unknown))}")

    settings = base

    if "mqtt_output_enabled" in raw:
        value = raw["mqtt_output_enabled"]
        if not isinstance(value, bool):
            raise ValueError("mqtt_output_enabled must be a boolean")
        settings["mqtt_output_enabled"] = value

    if "mqtt_topic_prefix" in raw:
        value = raw["mqtt_topic_prefix"]
        if not isinstance(value, str):
            raise ValueError("mqtt_topic_prefix must be a string")
        prefix = value.strip()
        if not prefix:
            raise ValueError("mqtt_topic_prefix must not be empty")
        if len(prefix) > MAX_TOPIC_PREFIX_LENGTH:
            raise ValueError(
                f"mqtt_topic_prefix must be at most {MAX_TOPIC_PREFIX_LENGTH} characters"
            )
        if any(char in prefix for char in ("+", "#")):
            raise ValueError("mqtt_topic_prefix must not contain MQTT wildcards")
        settings["mqtt_topic_prefix"] = prefix

    if "ble_min_rssi" in raw:
        value = _finite_number(raw["ble_min_rssi"], "ble_min_rssi")
        if value < -120 or value > 0:
            raise ValueError("ble_min_rssi must be between -120 and 0")
        settings["ble_min_rssi"] = int(value) if value.is_integer() else value

    if "ble_retention_seconds" in raw:
        value = _finite_number(raw["ble_retention_seconds"], "ble_retention_seconds")
        if value < 10 or value > 86400:
            raise ValueError("ble_retention_seconds must be between 10 and 86400")
        settings["ble_retention_seconds"] = int(value) if value.is_integer() else value

    if "ble_min_seen" in raw:
        settings["ble_min_seen"] = _int_in_range(
            raw["ble_min_seen"], "ble_min_seen", 1, 1000
        )

    if "scanner_area_overrides" in raw:
        value = raw["scanner_area_overrides"]
        if value is None:
            value = {}
        if not isinstance(value, Mapping):
            raise ValueError("scanner_area_overrides must be an object")
        overrides: dict[str, str] = {}
        for key, area_id in value.items():
            if not isinstance(key, str) or not key.strip():
                raise ValueError("scanner_area_overrides keys must be non-empty strings")
            if not isinstance(area_id, str) or not area_id.strip():
                raise ValueError(
                    "scanner_area_overrides values must be non-empty area IDs"
                )
            clean_key = key.strip()
            clean_area = area_id.strip()
            if len(clean_key) > MAX_OVERRIDE_KEY_LENGTH:
                raise ValueError("scanner_area_overrides key is too long")
            if len(clean_area) > MAX_OVERRIDE_VALUE_LENGTH:
                raise ValueError("scanner_area_overrides area ID is too long")
            overrides[clean_key] = clean_area
        if len(overrides) > MAX_OVERRIDE_ENTRIES:
            raise ValueError("scanner_area_overrides has too many entries")
        settings["scanner_area_overrides"] = overrides

    return settings


def validate_rooms(raw: Any) -> dict[str, dict[str, Any]]:
    """Validate and normalize rooms keyed by HA area ID."""
    if not isinstance(raw, Mapping):
        raise ValueError("rooms must be an object keyed by area ID")

    rooms: dict[str, dict[str, Any]] = {}
    for raw_room_id, raw_room in raw.items():
        if not isinstance(raw_room_id, str) or not raw_room_id.strip():
            raise ValueError("room IDs must be non-empty strings")
        room_id = raw_room_id.strip()
        if len(room_id) > MAX_ROOM_ID_LENGTH:
            raise ValueError(
                f"room ID {room_id!r} must be at most {MAX_ROOM_ID_LENGTH} characters"
            )
        if room_id in rooms:
            raise ValueError(f"duplicate room id {room_id!r} after trimming")
        if not isinstance(raw_room, Mapping):
            raise ValueError(f"room {room_id!r} must be an object")

        name = _checked_string(
            raw_room.get("name"),
            f"room {room_id!r} name",
            required=True,
            max_length=MAX_ROOM_NAME_LENGTH,
        )

        raw_polygon = raw_room.get("polygon")
        if not isinstance(raw_polygon, list) or len(raw_polygon) < 3:
            raise ValueError(
                f"room {room_id!r} must have at least 3 polygon points"
            )
        if len(raw_polygon) > MAX_POLYGON_POINTS:
            raise ValueError(
                f"room {room_id!r} polygon must have at most {MAX_POLYGON_POINTS} points"
            )
        polygon: list[dict[str, float]] = []
        for index, raw_point in enumerate(raw_polygon):
            if not isinstance(raw_point, Mapping) or "x" not in raw_point or "y" not in raw_point:
                raise ValueError(
                    f"room {room_id!r} polygon point {index} must have x and y"
                )
            polygon.append(
                {
                    "x": _bounded_coordinate(
                        raw_point["x"], f"room {room_id!r} polygon point {index} x"
                    ),
                    "y": _bounded_coordinate(
                        raw_point["y"], f"room {room_id!r} polygon point {index} y"
                    ),
                }
            )

        raw_sensors = raw_room.get("sensors", [])
        if raw_sensors is None:
            raw_sensors = []
        if not isinstance(raw_sensors, list):
            raise ValueError(f"room {room_id!r} sensors must be a list")
        if len(raw_sensors) > MAX_SENSORS_PER_ROOM:
            raise ValueError(
                f"room {room_id!r} may have at most {MAX_SENSORS_PER_ROOM} sensors"
            )

        sensors: list[dict[str, Any]] = []
        seen_sensor_ids: set[str] = set()
        for index, raw_sensor in enumerate(raw_sensors):
            if not isinstance(raw_sensor, Mapping):
                raise ValueError(
                    f"room {room_id!r} sensor {index} must be an object"
                )

            raw_sensor_id = raw_sensor.get("id")
            if not isinstance(raw_sensor_id, str) or not raw_sensor_id.strip():
                raise ValueError(
                    f"room {room_id!r} sensor {index} id is required"
                )
            sensor_id = raw_sensor_id.strip()
            if len(sensor_id) > MAX_SENSOR_ID_LENGTH:
                raise ValueError(
                    f"room {room_id!r} sensor id {sensor_id!r} must be at most "
                    f"{MAX_SENSOR_ID_LENGTH} characters"
                )
            if sensor_id in seen_sensor_ids:
                raise ValueError(
                    f"room {room_id!r} has duplicate sensor id {sensor_id!r}"
                )
            seen_sensor_ids.add(sensor_id)

            raw_prefix = raw_sensor.get("entity_prefix")
            if not isinstance(raw_prefix, str) or not raw_prefix.strip():
                raise ValueError(
                    f"room {room_id!r} sensor {sensor_id!r} entity_prefix is required"
                )
            entity_prefix = normalize_entity_prefix(raw_prefix)
            if len(entity_prefix) > MAX_ENTITY_PREFIX_LENGTH:
                raise ValueError(
                    f"room {room_id!r} sensor {sensor_id!r} entity_prefix must be "
                    f"at most {MAX_ENTITY_PREFIX_LENGTH} characters"
                )
            if not entity_prefix or not _PREFIX_RE.match(entity_prefix):
                raise ValueError(
                    f"room {room_id!r} sensor {sensor_id!r} entity_prefix must "
                    "contain only letters, numbers and underscores"
                )

            target_count_raw = raw_sensor.get("target_count", 3)
            target_count = _int_in_range(
                target_count_raw,
                f"room {room_id!r} sensor {sensor_id!r} target_count",
                1,
                3,
            )

            x = _bounded_coordinate(
                raw_sensor.get("x", 0), f"room {room_id!r} sensor {sensor_id!r} x"
            )
            y = _bounded_coordinate(
                raw_sensor.get("y", 0), f"room {room_id!r} sensor {sensor_id!r} y"
            )
            rotation = _bounded_rotation(
                raw_sensor.get("rotation_degrees", 0),
                f"room {room_id!r} sensor {sensor_id!r} rotation_degrees",
            )

            sensors.append(
                {
                    "id": sensor_id,
                    "x": x,
                    "y": y,
                    "rotation_degrees": rotation,
                    "entity_prefix": entity_prefix,
                    "target_count": target_count,
                }
            )

        rooms[room_id] = {"name": name, "polygon": polygon, "sensors": sensors}

    return rooms


def validate_profiles(raw: Any) -> list[dict[str, Any]]:
    """Validate and normalize BLE profiles with globally unique device ownership."""
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise ValueError("profiles must be a list")

    profiles: list[dict[str, Any]] = []
    seen_profile_ids: set[str] = set()
    seen_addresses: dict[str, str] = {}

    for index, raw_profile in enumerate(raw):
        if not isinstance(raw_profile, Mapping):
            raise ValueError(f"profile {index} must be an object")

        raw_id = raw_profile.get("id")
        if not isinstance(raw_id, str) or not raw_id.strip():
            raise ValueError(f"profile {index} id is required")
        profile_id = raw_id.strip()
        if len(profile_id) > MAX_PROFILE_ID_LENGTH:
            raise ValueError(
                f"profile id {profile_id!r} must be at most "
                f"{MAX_PROFILE_ID_LENGTH} characters"
            )
        if profile_id in seen_profile_ids:
            raise ValueError(f"duplicate profile id {profile_id!r}")
        seen_profile_ids.add(profile_id)

        name = _checked_string(
            raw_profile.get("name"),
            f"profile {profile_id!r} name",
            required=True,
            max_length=MAX_PROFILE_NAME_LENGTH,
        )

        raw_color = raw_profile.get("color")
        if not isinstance(raw_color, str) or not _COLOR_RE.match(raw_color.strip()):
            raise ValueError(f"profile {profile_id!r} color must be a #RRGGBB hex color")
        color = raw_color.strip().lower()

        raw_devices = raw_profile.get("devices", [])
        if raw_devices is None:
            raw_devices = []
        if not isinstance(raw_devices, list):
            raise ValueError(f"profile {profile_id!r} devices must be a list")

        devices: list[dict[str, Any]] = []
        profile_addresses: set[str] = set()
        has_main = False
        for device_index, raw_device in enumerate(raw_devices):
            if not isinstance(raw_device, Mapping):
                raise ValueError(
                    f"profile {profile_id!r} device {device_index} must be an object"
                )
            raw_address = raw_device.get("address")
            if not isinstance(raw_address, str) or not raw_address.strip():
                raise ValueError(
                    f"profile {profile_id!r} device {device_index} address is required"
                )
            address = raw_address.strip().upper()
            if len(address) > MAX_DEVICE_ADDRESS_LENGTH:
                raise ValueError(
                    f"profile {profile_id!r} device {device_index} address is too long"
                )
            if address in profile_addresses:
                raise ValueError(
                    f"profile {profile_id!r} has duplicate device {address}"
                )
            if address in seen_addresses:
                raise ValueError(
                    f"BLE device {address} is assigned to multiple profiles "
                    f"({seen_addresses[address]!r} and {profile_id!r})"
                )
            seen_addresses[address] = profile_id
            profile_addresses.add(address)

            raw_device_name = raw_device.get("name", "")
            if raw_device_name is None:
                raw_device_name = ""
            if not isinstance(raw_device_name, str):
                raise ValueError(
                    f"profile {profile_id!r} device {address} name must be a string"
                )
            device_name = raw_device_name.strip()
            if len(device_name) > MAX_DEVICE_NAME_LENGTH:
                raise ValueError(
                    f"profile {profile_id!r} device {address} name must be at most "
                    f"{MAX_DEVICE_NAME_LENGTH} characters"
                )

            raw_main = raw_device.get("main", False)
            if not isinstance(raw_main, bool):
                raise ValueError(
                    f"profile {profile_id!r} device {address} main must be a boolean"
                )
            main = raw_main
            if main:
                if has_main:
                    main = False
                else:
                    has_main = True

            devices.append(
                {
                    "address": address,
                    "name": device_name,
                    "main": main,
                }
            )

        profiles.append(
            {
                "id": profile_id,
                "name": name,
                "color": color,
                "devices": devices,
            }
        )

    return profiles
