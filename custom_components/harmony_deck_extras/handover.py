"""Hand-over of the NG settings of 0.2.x (token and address per hub) to Harmony Deck, once at start.

Since 0.3.0 Harmony Deck handles Harmony NG hubs itself (Settings > Hub > room > Connection). The tokens that were
entered in Harmony Deck Extras 0.2.x are passed to ``harmony_deck.hubsettings.async_import_ng`` (Harmony Deck 0.40
and newer) and then deleted here, so they live in one place only. Harmony Deck never overwrites a token it already
has. Without a suitable Harmony Deck the settings stay untouched and one warning is logged.

Nothing here logs a token, an address or the settings.
"""

from __future__ import annotations

import inspect
import logging
from collections.abc import Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_HOST, CONF_HUBS, CONF_TOKEN, DECK_DOMAIN, DOMAIN, HARMONY_DOMAIN

_LOGGER = logging.getLogger(__name__)

DECK_REQUIRED = "Deck >= 0.40 required for Harmony NG"
_WARNED = f"{DOMAIN}_ng_handover_warned"
NG_KEYS = (CONF_HUBS, CONF_TOKEN, CONF_HOST)


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def has_ng_settings(entry: ConfigEntry) -> bool:
    """True while any NG key of 0.2.x is stored (in the options or in the data of the first setup)."""
    return any(k in (entry.options or {}) for k in NG_KEYS) or any(k in (entry.data or {}) for k in (CONF_TOKEN, CONF_HOST))


def ng_settings(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, dict[str, str]]:
    """{harmony entry id: {"token", "host"}} to hand over: only hubs with a token.

    A hub's own entry in ``options["hubs"]`` wins; a hub without one gets the shared token of 0.2.0 (as 0.2.x did
    at start). The shared address is never used (one address for several hubs would make them all ask the same hub).
    """
    hubs = (entry.options or {}).get(CONF_HUBS)
    hubs = hubs if isinstance(hubs, dict) else {}
    out: dict[str, dict[str, str]] = {}
    for hub_id, item in hubs.items():
        if isinstance(hub_id, str) and isinstance(item, dict) and _text(item.get(CONF_TOKEN)):
            out[hub_id] = {CONF_TOKEN: _text(item.get(CONF_TOKEN)), CONF_HOST: _text(item.get(CONF_HOST))}
    shared = _text((entry.options or {}).get(CONF_TOKEN, (entry.data or {}).get(CONF_TOKEN)))
    if shared:
        for harmony in hass.config_entries.async_entries(HARMONY_DOMAIN):
            if harmony.entry_id not in hubs:
                out[harmony.entry_id] = {CONF_TOKEN: shared, CONF_HOST: ""}
    return out


def _deck_importer() -> Callable[..., Any] | None:
    """``harmony_deck.hubsettings.async_import_ng``, or None (Harmony Deck missing or older than 0.40)."""
    try:
        from custom_components.harmony_deck.hubsettings import async_import_ng
    except Exception:  # noqa: BLE001 - Harmony Deck is optional; any import problem means "not available"
        return None
    return async_import_ng if callable(async_import_ng) else None


def _warn_once(hass: HomeAssistant, reason: str) -> None:
    if hass.data.get(_WARNED):
        return
    hass.data[_WARNED] = True
    _LOGGER.warning(
        "Harmony Deck Extras: %s (%s). The Harmony NG settings stay in Harmony Deck Extras until they can be handed "
        "over; Harmony NG hubs are handled by Harmony Deck (Settings > Hub > room > Connection)",
        DECK_REQUIRED,
        reason,
    )


def _drop_ng_settings(hass: HomeAssistant, entry: ConfigEntry) -> None:
    options = {k: v for k, v in (entry.options or {}).items() if k not in NG_KEYS}
    data = {k: v for k, v in (entry.data or {}).items() if k not in (CONF_TOKEN, CONF_HOST)}
    hass.config_entries.async_update_entry(entry, data=data, options=options)


async def async_hand_over_ng(hass: HomeAssistant, entry: ConfigEntry) -> int | None:
    """Hand the NG settings over to Harmony Deck and delete them here.

    Returns the number of hubs Harmony Deck took over, 0 when there was nothing to hand over (leftovers without a
    token are simply deleted), or None when the settings were kept (Harmony Deck missing, too old, not set up, or the
    call failed). Call it before an update listener is added, so the change does not reload the entry.
    """
    if not has_ng_settings(entry):
        return 0
    settings = ng_settings(hass, entry)
    changed = 0
    if settings:
        importer = _deck_importer()
        if importer is None:
            _warn_once(hass, "Harmony Deck is not installed or too old")
            return None
        if not hass.config_entries.async_entries(DECK_DOMAIN):
            _warn_once(hass, "Harmony Deck is not set up")
            return None
        try:
            result = importer(hass, settings)
            if inspect.isawaitable(result):
                result = await result
            changed = int(result or 0)
        except Exception as err:  # noqa: BLE001 - never lose the tokens because of a failing hand-over
            _LOGGER.warning("Harmony Deck Extras: hand-over of the Harmony NG settings failed (%s); they are kept", type(err).__name__)
            return None
    _drop_ng_settings(hass, entry)
    if settings:
        _LOGGER.info(
            "Harmony Deck Extras: Harmony NG settings of %d hub(s) handed over to Harmony Deck (%d taken over, the rest "
            "were already set there) and deleted here",
            len(settings),
            changed,
        )
    return changed
