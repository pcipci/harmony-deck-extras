"""Core source: the hub configuration the Harmony integration of Home Assistant keeps in memory.

This is the only place that reads it (``entry.runtime_data._client.config``). It is not a public interface of Home
Assistant and may change with any update; every step is therefore checked, and anything unexpected simply gives None
(Harmony Deck then uses its public data).

``hub_config`` is called for every card request: it only reads memory and never does network access. The
configuration is offered unchanged. Harmony Deck asks this source only for original Logitech hubs; Harmony NG hubs
are handled by Harmony Deck itself.
"""

from __future__ import annotations

from typing import Any

from .const import HARMONY_DOMAIN

POWER_OFF_ACTIVITY = "-1"


class CoreSource:
    """Hub source for Harmony Deck (see ``harmony_deck.sources``): exact key routing, setup and device details."""

    name = "core"

    @staticmethod
    def raw_config(entry: Any) -> dict[str, Any] | None:
        """The unchanged configuration of the Core integration (never modify it), or None."""
        try:
            if getattr(entry, "domain", HARMONY_DOMAIN) != HARMONY_DOMAIN:
                return None
            data = getattr(entry, "runtime_data", None)
            client = getattr(data, "_client", None)
            config = getattr(client, "config", None)
        except Exception:  # noqa: BLE001 - an attribute that became a failing property
            return None
        return config if isinstance(config, dict) else None

    def hub_config(self, entry: Any) -> dict[str, Any] | None:
        """Hub configuration of a Harmony config entry, or None."""
        return self.raw_config(entry)


def activity_overview(config: Any) -> list[dict[str, Any]]:
    """[{label, devices: [{label, input}]}] per activity (without PowerOff): the devices with an input in ``fixit``."""
    devices = config.get("device") if isinstance(config, dict) else None
    names = {
        str(d.get("id")): str(d.get("label", ""))
        for d in (devices if isinstance(devices, list) else [])
        if isinstance(d, dict)
    }
    acts = config.get("activity") if isinstance(config, dict) else None
    out: list[dict[str, Any]] = []
    for act in acts if isinstance(acts, list) else []:
        if not isinstance(act, dict) or str(act.get("id")) == POWER_OFF_ACTIVITY:
            continue
        fixit = act.get("fixit")
        entries: list[dict[str, Any]] = []
        if isinstance(fixit, dict):
            for dev, data in fixit.items():
                value = data.get("Input") if isinstance(data, dict) else None
                if isinstance(value, str) and value:
                    entries.append({"label": names.get(str(dev), str(dev)), "input": value})
        out.append({"label": str(act.get("label", "")), "devices": entries})
    return out


def overview(harmony_entry: Any) -> dict[str, Any]:
    """Facts about the Core content of one hub for the sensor and the diagnostics (memory only, no addresses)."""
    config = CoreSource.raw_config(harmony_entry)
    acts = activity_overview(config) if config is not None else []
    devices = config.get("device") if isinstance(config, dict) else None
    return {
        "name": getattr(harmony_entry, "title", ""),
        "readable": config is not None,
        "devices": len(devices) if isinstance(devices, list) else 0,
        "activities": len(acts),
        "activities_with_input": sum(1 for a in acts if a["devices"]),
        "activity_details": acts,
    }
