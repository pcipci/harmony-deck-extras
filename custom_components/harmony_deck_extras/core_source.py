"""Core source: the hub configuration the Harmony integration of Home Assistant keeps in memory.

This is the only place that reads it. It is not a public interface of Home Assistant and may change with any
update; every step is therefore checked, and anything unexpected simply gives None (Harmony Deck then uses its
public data).

``hub_config`` is called for every card request: it only reads memory and never does network access. On a Harmony NG
hub the inputs that the NG interface knows are filled into a copy (see ``manager.py``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .const import HARMONY_DOMAIN

if TYPE_CHECKING:
    from .manager import NgManager


class CoreSource:
    """Hub source for Harmony Deck (see ``harmony_deck.sources``): exact key routing, setup and device details."""

    name = "core"

    def __init__(self, manager: NgManager | None = None) -> None:
        self._manager = manager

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
        config = self.raw_config(entry)
        if config is None or self._manager is None:
            return config
        try:
            return self._manager.enriched_config(entry, config)
        except Exception:  # noqa: BLE001
            return config
