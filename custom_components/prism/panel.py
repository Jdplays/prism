"""Panel and static asset registration for PRISM."""

from __future__ import annotations

import inspect
import logging
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import (
    DOMAIN,
    PANEL_COMPONENT_NAME,
    PANEL_ICON,
    PANEL_MODULE_URL,
    PANEL_TITLE,
    PANEL_URL_PATH,
    STATIC_URL_PATH,
)

_LOGGER = logging.getLogger(__name__)
_FRONTEND_DIR = Path(__file__).parent / "frontend"


async def _maybe_await(value):
    if inspect.isawaitable(value):
        return await value
    return value


async def async_register_panel(hass: HomeAssistant) -> bool:
    """Register the static path and sidebar panel. Returns True if registered."""
    if not hass.data.get(f"{DOMAIN}_static_registered"):
        await _async_register_static(hass)
        hass.data[f"{DOMAIN}_static_registered"] = True

    if hass.data.get(f"{DOMAIN}_panel_registered"):
        return False

    try:
        result = panel_custom.async_register_panel(
            hass,
            webcomponent_name=PANEL_COMPONENT_NAME,
            frontend_url_path=PANEL_URL_PATH,
            sidebar_title=PANEL_TITLE,
            sidebar_icon=PANEL_ICON,
            module_url=PANEL_MODULE_URL,
            config={},
            require_admin=False,
            embed_iframe=False,
        )
        await _maybe_await(result)
    except Exception:  # pragma: no cover - depends on HA version
        _LOGGER.exception("Failed to register PRISM panel")
        raise

    hass.data[f"{DOMAIN}_panel_registered"] = True
    return True


async def _async_register_static(hass: HomeAssistant) -> None:
    static_dir = str(_FRONTEND_DIR)
    try:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL_PATH, static_dir, False)]
        )
    except Exception as err:  # pragma: no cover - HA version compatibility
        # Older HA versions expose a synchronous registration helper. On
        # modern HA a duplicate registration may also raise; treat that as OK.
        if "already" in str(err).lower():
            _LOGGER.debug("PRISM static path already registered")
            return
        legacy = getattr(hass.http, "register_static_path", None)
        if legacy is None:
            raise
        _LOGGER.debug("Using legacy static path registration: %s", err)
        legacy(STATIC_URL_PATH, static_dir, False)


async def async_unregister_panel(hass: HomeAssistant) -> None:
    """Remove the sidebar panel on integration unload/reload."""
    if not hass.data.get(f"{DOMAIN}_panel_registered"):
        return
    try:
        result = frontend.async_remove_panel(hass, PANEL_URL_PATH)
        await _maybe_await(result)
    except Exception as err:  # pragma: no cover - panel may already be gone
        _LOGGER.debug("Could not remove PRISM panel: %s", err)
    finally:
        hass.data[f"{DOMAIN}_panel_registered"] = False
