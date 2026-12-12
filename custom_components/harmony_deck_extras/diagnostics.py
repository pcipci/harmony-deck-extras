"""Diagnostics: per integration (summary of every hub) and per hub device (live NG data and the activity mapping).

The device download fetches the raw NG data live and scrubs it: tokens and similar keys, Bluetooth/MAC addresses,
IP addresses and host names never appear in it.
"""

from __future__ import annotations

import re
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntry

from .const import DOMAIN
from .core_source import CoreSource
from .ng import INPUT_PREFIX, _core_activities

REDACTED = "[redacted]"
_SECRET_KEY = re.compile(r"token|password|passwd|secret|authorization", re.IGNORECASE)
_MAC = re.compile(r"(?<![0-9A-Fa-f])(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f])")
_HEX12 = re.compile(r"(?<![0-9A-Za-z])[0-9A-Fa-f]{12}(?![0-9A-Za-z])")
_IPV4 = re.compile(r"(?<![0-9.])(?:\d{1,3}\.){3}\d{1,3}(?![0-9])")
_IPV6 = re.compile(r"(?<![0-9A-Za-z:])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![0-9A-Za-z:])")
_HOST = re.compile(r"(?<![\w.-])(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}(?![\w-])")


def _mask(value: Any) -> str:
    return value if value == "not set" else "***"


def scrub(value: Any) -> Any:
    """Copy of ``value`` without secrets, MAC addresses, IP addresses and host names (strings, keys and values)."""
    if isinstance(value, dict):
        return {
            scrub(str(k)): (_mask(v) if _SECRET_KEY.search(str(k)) else scrub(v))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [scrub(v) for v in value]
    if isinstance(value, str):
        for pattern in (_MAC, _IPV4, _IPV6, _HEX12, _HOST):
            value = pattern.sub(REDACTED, value)
        return value
    return value


def _items(payload: Any, *keys: str) -> list[Any]:
    if isinstance(payload, dict):
        for key in keys:
            if isinstance(payload.get(key), list):
                return payload[key]
    return payload if isinstance(payload, list) else []


def _inventory_names(inventory: Any) -> dict[str, str]:
    """{NG device id: name} from the inventory (tolerant: a list or a dict with devices)."""
    names: dict[str, str] = {}
    for item in _items(inventory, "devices", "inventory", "items"):
        if isinstance(item, dict):
            dev = item.get("id", item.get("deviceId"))
            name = item.get("name", item.get("label"))
            if dev is not None and isinstance(name, str):
                names[str(dev)] = name
    return names


def build_mapping(core: Any, activities: Any, inventory: Any) -> dict[str, Any]:
    """Per core activity: the NG devices with names and input, plus the ignored startSequence commands."""
    names = _inventory_names(inventory)
    core_names = {
        str(d.get("id")): str(d.get("label", ""))
        for d in (core.get("device") if isinstance(core, dict) and isinstance(core.get("device"), list) else [])
        if isinstance(d, dict)
    }
    by_name = {
        a["name"].strip().casefold(): a
        for a in reversed(_items(activities, "activities"))
        if isinstance(a, dict) and isinstance(a.get("name"), str)
    }
    result: list[dict[str, Any]] = []
    ignored: list[dict[str, Any]] = []
    for act in _core_activities(core):
        label = act.get("label")
        ng = by_name.get(label.strip().casefold()) if isinstance(label, str) else None
        entry: dict[str, Any] = {"activity": label, "ng_activity_found": ng is not None, "devices": []}
        result.append(entry)
        if ng is None:
            continue
        steps = [
            s for s in (ng.get("startSequence") if isinstance(ng.get("startSequence"), list) else [])
            if isinstance(s, dict) and s.get("type") == "Command"
        ]
        for step in steps:
            command, dev = step.get("command"), step.get("deviceId")
            if not isinstance(command, str) or not command.startswith(INPUT_PREFIX) or len(command) <= len(INPUT_PREFIX):
                reason = "not an Input command"
            elif str(dev) not in core_names:
                reason = "unknown device in the Core configuration"
            else:
                continue
            ignored.append({"activity": label, "deviceId": dev, "command": command, "reason": reason})
        for raw in ng.get("deviceIds") if isinstance(ng.get("deviceIds"), list) else []:
            dev = str(raw)
            commands = [{"deviceId": s.get("deviceId"), "command": s.get("command")} for s in steps if str(s.get("deviceId")) == dev]
            entry["devices"].append({
                "ng_device_id": dev,
                "ng_device_name": names.get(dev),
                "core_device_name": core_names.get(dev),
                "input_found": any(
                    isinstance(c["command"], str) and c["command"].startswith(INPUT_PREFIX) and len(c["command"]) > len(INPUT_PREFIX)
                    for c in commands
                ),
                "startSequence_commands": commands,
            })
    return {"activities": result, "ignored_commands": ignored}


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
            "status": o["status"],
            "same_address_as": o["same_address_as"],
            "last_success": o["last_success"],
            "core_devices": o["devices"],
            "core_activities": o["activities"],
            "activities": [a for a in o["activity_details"]],
        })
    return {"hubs": hubs}


async def async_get_device_diagnostics(hass: HomeAssistant, entry: ConfigEntry, device: DeviceEntry) -> dict[str, Any]:
    """One hub: mode, status, live raw NG data (activities, inventory) and the mapping, scrubbed."""
    manager = entry.runtime_data.manager
    hub_id = next((i for d, i in device.identifiers if d == DOMAIN), None)
    harmony_entry = hass.config_entries.async_get_entry(hub_id) if hub_id else None
    if harmony_entry is None:
        return {"error": "Harmony entry not found"}
    o = manager.overview(harmony_entry)
    result: dict[str, Any] = {
        "name": o["name"],
        "mode": o["mode"],
        "ng_status": o["ng_status"],
        "status": o["status"],
        "token": "***" if o["token_set"] else "not set",
    }
    activities, reason = await manager.async_fetch_ng(harmony_entry.entry_id, "/api/activities")
    inventory, inv_reason = (None, reason) if reason else await manager.async_fetch_ng(harmony_entry.entry_id, "/api/inventory")
    result["live"] = {
        "activities": activities if reason is None else f"not fetched: {reason}",
        "inventory": inventory if inv_reason is None else f"not fetched: {inv_reason}",
    }
    if reason is None:
        result["mapping"] = build_mapping(CoreSource.raw_config(harmony_entry), activities, inventory)
    else:
        result["mapping"] = f"not available: {reason}"
    return scrub(result)
