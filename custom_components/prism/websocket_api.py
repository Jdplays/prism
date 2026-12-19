"""Websocket API commands for the PRISM sidebar panel."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .hub import PrismHub

_LOGGER = logging.getLogger(__name__)


def _get_hub(hass: HomeAssistant) -> PrismHub | None:
    runtime = hass.data.get(DOMAIN)
    if not isinstance(runtime, dict):
        return None
    hub = runtime.get("hub")
    return hub if isinstance(hub, PrismHub) else None


def _send_not_loaded(connection: Any, msg: dict[str, Any]) -> None:
    connection.send_error(
        msg["id"], "not_loaded", "PRISM integration is not loaded"
    )


def _send_unauthorized(connection: Any, msg: dict[str, Any]) -> None:
    connection.send_error(
        msg["id"],
        "unauthorized",
        "Admin privileges are required to change PRISM configuration",
    )


def _is_admin(connection: Any) -> bool:
    user = getattr(connection, "user", None)
    return bool(getattr(user, "is_admin", False))


@websocket_api.websocket_command(
    {vol.Required("type"): "prism/get_bootstrap"}
)
@websocket_api.async_response
async def websocket_get_bootstrap(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return initial configuration, live state, and discovered devices."""
    hub = _get_hub(hass)
    if hub is None:
        _send_not_loaded(connection, msg)
        return
    connection.send_result(msg["id"], hub.build_bootstrap())


@websocket_api.websocket_command(
    {vol.Required("type"): "prism/subscribe_state"}
)
@websocket_api.async_response
async def websocket_subscribe_state(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Subscribe to tracked state updates with profile labels."""
    hub = _get_hub(hass)
    if hub is None:
        _send_not_loaded(connection, msg)
        return

    msg_id = msg["id"]

    @callback
    def _forward(payload: dict[str, Any]) -> None:
        connection.send_event(msg_id, payload)

    connection.send_result(msg_id)
    unsub = hub.add_state_listener(_forward)
    connection.subscriptions[msg_id] = unsub
    connection.send_event(msg_id, hub.get_latest_state_payload())


@websocket_api.websocket_command(
    {vol.Required("type"): "prism/subscribe_ble"}
)
@websocket_api.async_response
async def websocket_subscribe_ble(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Subscribe to discovered BLE device/scanner updates."""
    hub = _get_hub(hass)
    if hub is None:
        _send_not_loaded(connection, msg)
        return

    msg_id = msg["id"]

    @callback
    def _forward(payload: dict[str, Any]) -> None:
        connection.send_event(msg_id, payload)

    connection.send_result(msg_id)
    unsub = hub.add_ble_listener(_forward)
    connection.subscriptions[msg_id] = unsub
    connection.send_event(msg_id, hub.get_latest_ble_payload())


@websocket_api.websocket_command(
    {
        vol.Required("type"): "prism/save_rooms",
        vol.Required("rooms"): dict,
    }
)
@websocket_api.async_response
async def websocket_save_rooms(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Validate, persist, and apply room/sensor calibration configuration."""
    hub = _get_hub(hass)
    if hub is None:
        _send_not_loaded(connection, msg)
        return
    if not _is_admin(connection):
        _send_unauthorized(connection, msg)
        return
    try:
        rooms = await hub.async_save_rooms(msg["rooms"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_rooms", str(err))
        return
    except Exception as err:  # pragma: no cover - defensive
        _LOGGER.exception("Failed to save PRISM rooms")
        connection.send_error(msg["id"], "save_failed", str(err))
        return
    connection.send_result(msg["id"], {"rooms": rooms})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "prism/save_profiles",
        vol.Required("profiles"): list,
    }
)
@websocket_api.async_response
async def websocket_save_profiles(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Validate, persist, and apply BLE profiles."""
    hub = _get_hub(hass)
    if hub is None:
        _send_not_loaded(connection, msg)
        return
    if not _is_admin(connection):
        _send_unauthorized(connection, msg)
        return
    try:
        profiles = await hub.async_save_profiles(msg["profiles"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_profiles", str(err))
        return
    except Exception as err:  # pragma: no cover - defensive
        _LOGGER.exception("Failed to save PRISM profiles")
        connection.send_error(msg["id"], "save_failed", str(err))
        return
    connection.send_result(msg["id"], {"profiles": profiles})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "prism/save_settings",
        vol.Required("settings"): dict,
    }
)
@websocket_api.async_response
async def websocket_save_settings(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Validate, persist, and apply general settings."""
    hub = _get_hub(hass)
    if hub is None:
        _send_not_loaded(connection, msg)
        return
    if not _is_admin(connection):
        _send_unauthorized(connection, msg)
        return
    try:
        settings = await hub.async_save_settings(msg["settings"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_settings", str(err))
        return
    except Exception as err:  # pragma: no cover - defensive
        _LOGGER.exception("Failed to save PRISM settings")
        connection.send_error(msg["id"], "save_failed", str(err))
        return
    connection.send_result(msg["id"], {"settings": settings})


_COMMANDS = (
    websocket_get_bootstrap,
    websocket_subscribe_state,
    websocket_subscribe_ble,
    websocket_save_rooms,
    websocket_save_profiles,
    websocket_save_settings,
)


def async_register_websocket_commands(hass: HomeAssistant) -> None:
    """Register PRISM websocket commands once per Home Assistant runtime."""
    flag = f"{DOMAIN}_ws_registered"
    if hass.data.get(flag):
        return
    for command in _COMMANDS:
        websocket_api.async_register_command(hass, command)
    hass.data[flag] = True
