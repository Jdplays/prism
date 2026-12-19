"""PRISM Home Assistant custom integration."""

from __future__ import annotations

import logging

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


async def async_setup(hass, config) -> bool:
    """Set up the PRISM integration (entry-based only)."""
    return True


async def async_setup_entry(hass, entry) -> bool:
    """Set up PRISM from a config entry."""
    # Imported lazily so pure core modules remain importable without HA.
    from .hub import PrismHub

    runtime = hass.data.setdefault(DOMAIN, {})
    hub = PrismHub(hass, entry)
    runtime["hub"] = hub
    try:
        await hub.async_start()
    except Exception:
        runtime.pop("hub", None)
        await hub.async_stop()
        raise
    return True


async def async_unload_entry(hass, entry) -> bool:
    """Unload PRISM, stopping listeners/timers and removing the panel."""
    runtime = hass.data.get(DOMAIN)
    if not isinstance(runtime, dict):
        return True
    hub = runtime.pop("hub", None)
    if hub is not None:
        await hub.async_stop()
    return True
