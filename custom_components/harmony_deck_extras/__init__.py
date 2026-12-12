"""Harmony Deck Extras: offers the hub configuration of the Harmony integration to Harmony Deck as a core source."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_time_interval

from .const import ACTIVITIES_INTERVAL, DOMAIN, MODE_INTERVAL
from .core_source import CoreSource
from .manager import NgManager

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR]


class ExtrasData:
    """Runtime data of the config entry."""

    def __init__(self, manager: NgManager, source: CoreSource) -> None:
        self.manager = manager
        self.source = source
        self.registered = False


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Start the background checks and register the core source with Harmony Deck."""
    manager = NgManager(hass, entry)
    manager.migrate_settings()      # before the update listener exists: no reload
    manager.sync_entries()
    data = ExtrasData(manager, CoreSource(manager))
    entry.runtime_data = data

    try:
        from custom_components.harmony_deck.sources import register_source
    except ImportError:
        _LOGGER.warning("Harmony Deck is not installed (or too old for hub sources); Harmony Deck Extras has nothing to do")
    else:
        register_source(hass, data.source)
        data.registered = True

    async def _modes(_now=None) -> None:
        await manager.async_refresh_modes()

    async def _activities(_now=None) -> None:
        await manager.async_refresh_activities()

    # Never block the start of Home Assistant: the first checks run in the background.
    entry.async_create_background_task(hass, manager.async_refresh_all(), f"{DOMAIN} first check")
    entry.async_on_unload(async_track_time_interval(hass, _modes, MODE_INTERVAL))
    entry.async_on_unload(async_track_time_interval(hass, _activities, ACTIVITIES_INTERVAL))
    entry.async_on_unload(entry.add_update_listener(_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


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
