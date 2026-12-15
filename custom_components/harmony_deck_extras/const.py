"""Constants."""

from __future__ import annotations

DOMAIN = "harmony_deck_extras"
HARMONY_DOMAIN = "harmony"
DECK_DOMAIN = "harmony_deck"

# NG settings of 0.2.x, kept only until they are handed over to Harmony Deck (handover.py):
# options["hubs"][<harmony entry id>] = {token, host}; the shared token/host of 0.2.0 in data or options.
CONF_TOKEN = "token"
CONF_HOST = "host"
CONF_HUBS = "hubs"
