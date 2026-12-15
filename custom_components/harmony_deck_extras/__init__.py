"""Harmony Deck Extras: offers the hub configuration of the Harmony integration to Harmony Deck as a core source.

Only for original Logitech hubs: Harmony Deck asks this source only for them. Harmony NG hubs are handled by Harmony
Deck itself; the NG settings of 0.2.x are handed over to it once at start (``handover.py``).
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .core_source import CoreSource
from .handover import async_hand_over_ng

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR]


class ExtrasData:
    """Runtime data of the config entry."""

    def __init__(self, source: CoreSource) -> None:
        self.source = source
        self.registered = False


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Hand the NG settings of 0.2.x over to Harmony Deck (once) and register the core source with it."""
    await async_hand_over_ng(hass, entry)
    data = ExtrasData(CoreSource())
    entry.runtime_data = data

    try:
        from custom_components.harmony_deck.sources import register_source
    except ImportError:
        _LOGGER.warning("Harmony Deck is not installed (or too old for hub sources); Harmony Deck Extras has nothing to do")
    else:
        register_source(hass, data.source)
        data.registered = True

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Remove the core source again."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    data = getattr(entry, "runtime_data", None)
    if data is not None and data.registered:
        try:
            from custom_components.harmony_deck.sources import unregister_source
        except ImportError:
            return True
        unregister_source(hass, data.source)
    return True
