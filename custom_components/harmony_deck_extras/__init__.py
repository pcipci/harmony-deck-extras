"""Harmony Deck Extras: offers the hub configuration of the Harmony integration to Harmony Deck as a core source."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .core_source import CoreSource

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Register the core source with Harmony Deck."""
    try:
        from custom_components.harmony_deck.sources import register_source
    except ImportError:
        _LOGGER.warning("Harmony Deck is not installed (or too old for hub sources); Harmony Deck Extras has nothing to do")
        entry.runtime_data = None
        return True
    source = CoreSource()
    register_source(hass, source)
    entry.runtime_data = source
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Remove the core source again."""
    source = getattr(entry, "runtime_data", None)
    if source is not None:
        try:
            from custom_components.harmony_deck.sources import unregister_source
        except ImportError:
            return True
        unregister_source(hass, source)
    return True
