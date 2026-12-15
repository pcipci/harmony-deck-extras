"""Diagnostics of the integration: the Core content per hub (counts and the inputs per activity; no addresses)."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import HARMONY_DOMAIN
from .core_source import overview
from .handover import has_ng_settings


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    hubs = []
    for harmony_entry in hass.config_entries.async_entries(HARMONY_DOMAIN):
        o = overview(harmony_entry)
        hubs.append({
            "name": o["name"],
            "core_readable": o["readable"],
            "core_devices": o["devices"],
            "core_activities": o["activities"],
            "activities": o["activity_details"],
        })
    # "kept": NG settings of 0.2.x could not be handed over to Harmony Deck yet (the values are never shown)
    return {"hubs": hubs, "ng_settings": "kept" if has_ng_settings(entry) else "none"}
