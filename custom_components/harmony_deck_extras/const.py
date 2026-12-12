"""Constants."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "harmony_deck_extras"
HARMONY_DOMAIN = "harmony"

CONF_TOKEN = "token"
CONF_HOST = "host"
CONF_HUBS = "hubs"          # options["hubs"][<harmony entry id>] = {token, host}

NG_PORT = 8089
HEALTH_TIMEOUT = 3          # seconds
ACTIVITIES_TIMEOUT = 10     # seconds
MODE_INTERVAL = timedelta(minutes=10)
ACTIVITIES_INTERVAL = timedelta(minutes=5)

MODE_LOGITECH = "logitech"
MODE_NG = "ng"
MODE_UNKNOWN = "unknown"
MODES = [MODE_LOGITECH, MODE_NG, MODE_UNKNOWN]

STATUS_INACTIVE = "inactive"            # not an NG hub (or not checked yet): nothing to ask
STATUS_TOKEN_MISSING = "token_missing"
STATUS_UNAUTHORIZED = "unauthorized"
STATUS_UNREACHABLE = "unreachable"
STATUS_OK = "ok"
STATUS_MISMATCH = "mismatch"            # NG data does not fit the Core data of this hub (wrong address?)

SIGNAL_UPDATED = f"{DOMAIN}_updated"
