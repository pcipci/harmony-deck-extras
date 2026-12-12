"""Mode detection and NG data per Harmony config entry, kept in memory.

Network access happens only in the ``async_refresh_*`` methods, which run as background tasks. The synchronous
readers (``enriched_config``, ``overview``) only look at the cache. The token is never logged.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .const import (
    ACTIVITIES_TIMEOUT,
    CONF_HOST,
    CONF_HUBS,
    CONF_TOKEN,
    HARMONY_DOMAIN,
    HEALTH_TIMEOUT,
    MODE_LOGITECH,
    MODE_NG,
    MODE_UNKNOWN,
    SIGNAL_UPDATED,
    STATUS_INACTIVE,
    STATUS_MISMATCH,
    STATUS_OK,
    STATUS_TOKEN_MISSING,
    STATUS_UNAUTHORIZED,
    STATUS_UNREACHABLE,
)
from .core_source import CoreSource
from .ng import activity_overview, base_url, data_matches, enrich_config, is_ng_health

_LOGGER = logging.getLogger(__name__)


@dataclass
class HubState:
    """What is known about one Harmony config entry."""

    host: str | None = None
    mode: str = MODE_UNKNOWN
    ng_status: str = STATUS_INACTIVE
    activities: list[Any] | None = None
    last_success: datetime | None = None
    mode_checked: datetime | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def setting(entry: ConfigEntry, key: str) -> str:
    """A setting of the config entry: options win over the data of the first setup; always a stripped string."""
    value = entry.options.get(key, entry.data.get(key))
    return value.strip() if isinstance(value, str) else ""


def shared_setting(entry: ConfigEntry, key: str) -> str:
    """The old shared setting (0.2.0): options win over the data of the first setup."""
    return setting(entry, key)


def hub_setting(entry: ConfigEntry, hub_id: str, key: str) -> str:
    """Token or host of one hub: its own entry in ``options["hubs"]``, else the old shared value as fallback."""
    hubs = entry.options.get(CONF_HUBS)
    own = hubs.get(hub_id) if isinstance(hubs, dict) else None
    if isinstance(own, dict):
        value = own.get(key)
        return value.strip() if isinstance(value, str) else ""
    return shared_setting(entry, key)


def status_label(mode: str, ng_status: str) -> str:
    """Short status of a hub for the options summary."""
    if mode == MODE_LOGITECH:
        return "Logitech hub, no token needed"
    if mode != MODE_NG:
        return "not reachable"
    if ng_status == STATUS_TOKEN_MISSING:
        return "token missing"
    if ng_status == STATUS_OK:
        return "ok"
    if ng_status == STATUS_UNAUTHORIZED:
        return "token rejected"
    if ng_status == STATUS_MISMATCH:
        return "data does not match (wrong address?)"
    return "not reachable"


class NgManager:
    """Cache and refresh logic for all Harmony config entries."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.states: dict[str, HubState] = {}

    # --- settings -----------------------------------------------------------------------------------------------

    def token_for(self, hub_id: str) -> str:
        return hub_setting(self.entry, hub_id, CONF_TOKEN)

    def host_override_for(self, hub_id: str) -> str:
        return hub_setting(self.entry, hub_id, CONF_HOST)

    def migrate_settings(self) -> None:
        """Copy the old shared token into ``options["hubs"]`` for every hub that has no entry yet.

        The shared host is never copied: one address for several hubs would make them all ask the same hub. Each
        hub then uses the address of its Harmony entry unless an own address is entered.
        """
        shared = {k: shared_setting(self.entry, k) for k in (CONF_TOKEN, CONF_HOST)}
        if not any(shared.values()):
            return
        hubs = self.entry.options.get(CONF_HUBS)
        hubs = dict(hubs) if isinstance(hubs, dict) else {}
        missing = [e.entry_id for e in self.harmony_entries() if e.entry_id not in hubs]
        if not missing:
            return
        for hub_id in missing:
            hubs[hub_id] = {CONF_TOKEN: shared[CONF_TOKEN], CONF_HOST: ""}
        self.hass.config_entries.async_update_entry(self.entry, options={**self.entry.options, CONF_HUBS: hubs})

    def harmony_entries(self) -> list[ConfigEntry]:
        return list(self.hass.config_entries.async_entries(HARMONY_DOMAIN))

    def host_for(self, harmony_entry: ConfigEntry) -> str | None:
        host = self.host_override_for(harmony_entry.entry_id) or harmony_entry.data.get("host")
        return host.strip() if isinstance(host, str) and host.strip() else None

    def sync_entries(self) -> None:
        """Make the state table match the current Harmony entries (no network)."""
        current = {e.entry_id: e for e in self.harmony_entries()}
        for entry_id in list(self.states):
            if entry_id not in current:
                del self.states[entry_id]
        for entry_id, harmony_entry in current.items():
            state = self.states.setdefault(entry_id, HubState())
            host = self.host_for(harmony_entry)
            if host != state.host:
                self.states[entry_id] = HubState(host=host)

    # --- refresh (network, background only) ----------------------------------------------------------------------

    async def async_refresh_all(self) -> None:
        await self.async_refresh_modes()
        await self.async_refresh_activities()

    async def async_refresh_modes(self) -> None:
        self.sync_entries()
        await asyncio.gather(*(self._check_mode(i) for i in list(self.states)), return_exceptions=True)
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)

    async def async_refresh_activities(self) -> None:
        self.sync_entries()
        await asyncio.gather(*(self._fetch_activities(i) for i in list(self.states)), return_exceptions=True)
        async_dispatcher_send(self.hass, SIGNAL_UPDATED)

    async def _check_mode(self, entry_id: str) -> None:
        state = self.states.get(entry_id)
        if state is None:
            return
        url = base_url(state.host)
        mode = MODE_UNKNOWN if url is None else MODE_LOGITECH
        if url is not None:
            try:
                session = async_get_clientsession(self.hass)
                async with session.get(f"{url}/health", timeout=aiohttp.ClientTimeout(total=HEALTH_TIMEOUT)) as resp:
                    payload = await resp.json(content_type=None)
                if is_ng_health(payload):
                    mode = MODE_NG
            except (aiohttp.ClientError, TimeoutError, ValueError):
                pass
        state.mode_checked = dt_util.utcnow()
        state.mode = mode
        if mode != MODE_NG:
            state.ng_status = STATUS_INACTIVE
            state.activities = None
        elif state.ng_status == STATUS_INACTIVE:
            state.ng_status = STATUS_TOKEN_MISSING if not self.token_for(entry_id) else STATUS_UNREACHABLE

    async def _fetch_activities(self, entry_id: str) -> None:
        state = self.states.get(entry_id)
        if state is None or state.mode != MODE_NG:
            return
        token = self.token_for(entry_id)
        if not token:
            state.ng_status = STATUS_TOKEN_MISSING
            state.activities = None
            return
        url = base_url(state.host)
        if url is None:
            return
        try:
            session = async_get_clientsession(self.hass)
            async with session.get(
                f"{url}/api/activities",
                headers={"Authorization": f"Bearer {token}"},
                timeout=aiohttp.ClientTimeout(total=ACTIVITIES_TIMEOUT),
            ) as resp:
                if resp.status in (401, 403):
                    state.ng_status = STATUS_UNAUTHORIZED
                    state.activities = None
                    return
                if resp.status != 200:
                    state.ng_status = STATUS_UNREACHABLE
                    return
                payload = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            # Only the type: the message of a client error may contain request details.
            _LOGGER.debug("NG activities request failed: %s", type(err).__name__)
            state.ng_status = STATUS_UNREACHABLE
            return
        activities = payload.get("activities") if isinstance(payload, dict) else None
        if not isinstance(activities, list):
            state.ng_status = STATUS_UNREACHABLE
            return
        state.activities = activities
        state.ng_status = STATUS_OK if self._matches(entry_id, activities) else STATUS_MISMATCH
        state.last_success = dt_util.utcnow()

    def _matches(self, entry_id: str, activities: list[Any] | None) -> bool:
        """True unless the NG data clearly belongs to another hub than the Core data of this entry."""
        harmony_entry = next((e for e in self.harmony_entries() if e.entry_id == entry_id), None)
        return harmony_entry is None or data_matches(CoreSource.raw_config(harmony_entry), activities)

    def same_address(self, harmony_entry: ConfigEntry) -> list[str]:
        """Titles of the other Harmony entries whose address (after overrides) is the same as this one's."""
        host = self.host_for(harmony_entry)
        if host is None:
            return []
        return [
            e.title for e in self.harmony_entries()
            if e.entry_id != harmony_entry.entry_id and (self.host_for(e) or "").casefold() == host.casefold()
        ]

    async def async_fetch_ng(self, entry_id: str, path: str) -> tuple[Any, str | None]:
        """Live GET of an NG path with the hub's token: (JSON, None) or (None, reason). For diagnostics only."""
        state = self.states.get(entry_id)
        if state is None or state.mode != MODE_NG:
            return None, "not a Harmony NG hub"
        token = self.token_for(entry_id)
        if not token:
            return None, "no token set"
        url = base_url(state.host)
        if url is None:
            return None, "no hub address"
        try:
            session = async_get_clientsession(self.hass)
            async with session.get(
                f"{url}{path}",
                headers={"Authorization": f"Bearer {token}"},
                timeout=aiohttp.ClientTimeout(total=ACTIVITIES_TIMEOUT),
            ) as resp:
                if resp.status != 200:
                    return None, f"HTTP status {resp.status}"
                return await resp.json(content_type=None), None
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            return None, f"request failed: {type(err).__name__}"

    # --- readers (memory only) -----------------------------------------------------------------------------------

    def enriched_config(self, harmony_entry: Any, config: dict[str, Any]) -> dict[str, Any]:
        """The Core configuration, or a copy with the NG inputs; never network access."""
        state = self.states.get(getattr(harmony_entry, "entry_id", None))
        if state is None or state.mode != MODE_NG or not state.activities or state.ng_status == STATUS_MISMATCH:
            return config
        return enrich_config(config, state.activities)[0]

    def overview(self, harmony_entry: ConfigEntry) -> dict[str, Any]:
        """Facts about one hub for the sensor, the diagnostics and the options summary (memory only)."""
        state = self.states.get(harmony_entry.entry_id) or HubState(host=self.host_for(harmony_entry))
        raw = CoreSource.raw_config(harmony_entry)
        from_ng: set[tuple[str, str]] = set()
        config = raw
        if raw is not None and state.mode == MODE_NG and state.activities and state.ng_status != STATUS_MISMATCH:
            config, from_ng = enrich_config(raw, state.activities)
        acts = activity_overview(config, from_ng) if config is not None else []
        devices = config.get("device") if isinstance(config, dict) else None
        return {
            "name": harmony_entry.title,
            "host_known": state.host is not None,
            "host_override": bool(self.host_override_for(harmony_entry.entry_id)),
            "token_set": bool(self.token_for(harmony_entry.entry_id)),
            "status": status_label(state.mode, state.ng_status),
            "same_address_as": self.same_address(harmony_entry),
            "mode": state.mode,
            "ng_status": state.ng_status,
            "last_success": state.last_success.isoformat() if state.last_success else None,
            "devices": len(devices) if isinstance(devices, list) else 0,
            "activities": len(acts),
            "activities_with_input": sum(1 for a in acts if a["devices"]),
            "activity_details": acts,
        }
