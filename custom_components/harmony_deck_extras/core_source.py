"""Core source: the hub configuration the Harmony integration of Home Assistant keeps in memory.

This is the only place that reads it. It is not a public interface of Home Assistant and may change with any
update; every step is therefore checked, and anything unexpected simply gives None (Harmony Deck then uses its
public data).
"""

from __future__ import annotations

from typing import Any

HARMONY_DOMAIN = "harmony"


class CoreSource:
    """Hub source for Harmony Deck (see ``harmony_deck.sources``): exact key routing, setup and device details."""

    name = "core"

    def hub_config(self, entry: Any) -> dict[str, Any] | None:
        """Hub configuration of a Harmony config entry, or None."""
        try:
            if getattr(entry, "domain", HARMONY_DOMAIN) != HARMONY_DOMAIN:
                return None
            data = getattr(entry, "runtime_data", None)
            client = getattr(data, "_client", None)
            config = getattr(client, "config", None)
        except Exception:  # noqa: BLE001 - an attribute that became a failing property
            return None
        return config if isinstance(config, dict) else None
