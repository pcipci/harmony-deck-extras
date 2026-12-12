"""Diagnostics download: what was read from each Harmony hub (no token, no addresses, no command lists)."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    manager = entry.runtime_data.manager
    hubs = []
    for harmony_entry in manager.harmony_entries():
        o = manager.overview(harmony_entry)
        hubs.append({
            "name": o["name"],
            "token": "***" if o["token_set"] else "not set",
            "host_known": "yes" if o["host_known"] else "no",
            "host_override": "yes" if o["host_override"] else "no",
            "mode": o["mode"],
            "ng_status": o["ng_status"],
            "last_success": o["last_success"],
            "core_devices": o["devices"],
            "core_activities": o["activities"],
            "activities": [a for a in o["activity_details"]],
        })
    return {"hubs": hubs}
