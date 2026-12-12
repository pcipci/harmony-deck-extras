"""Config flow: optional token and host for Harmony NG hubs; the same two fields in the options."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import CONF_HOST, CONF_HUBS, CONF_TOKEN, DOMAIN, HARMONY_DOMAIN
from .manager import hub_setting

CONF_HUB = "hub"

_SCHEMA = vol.Schema({
    vol.Optional(CONF_TOKEN): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
    vol.Optional(CONF_HOST): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
})


def _clean(user_input: dict[str, Any]) -> dict[str, str]:
    return {k: str(user_input.get(k) or "").strip() for k in (CONF_TOKEN, CONF_HOST)}


class HarmonyDeckExtrasConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up Harmony Deck Extras."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HarmonyDeckExtrasOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(title="Harmony Deck Extras", data=_clean(user_input))
        return self.async_show_form(step_id="user", data_schema=_SCHEMA)


class HarmonyDeckExtrasOptionsFlow(OptionsFlow):
    """Pick a hub, set its token and address, return to the list; leaving the list without a hub saves."""

    def __init__(self) -> None:
        self._hubs: dict[str, dict[str, str]] | None = None
        self._hub_id: str | None = None

    def _manager(self) -> Any:
        return getattr(getattr(self.config_entry, "runtime_data", None), "manager", None)

    def _harmony_entries(self) -> list[ConfigEntry]:
        return list(self.hass.config_entries.async_entries(HARMONY_DOMAIN))

    def _current(self, hub_id: str) -> dict[str, str]:
        """Own values of the hub (changed in this flow, else stored, else the old shared fallback)."""
        if self._hubs is not None and hub_id in self._hubs:
            return self._hubs[hub_id]
        return {k: hub_setting(self.config_entry, hub_id, k) for k in (CONF_TOKEN, CONF_HOST)}

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._hubs is None:
            stored = self.config_entry.options.get(CONF_HUBS)
            self._hubs = {k: dict(v) for k, v in stored.items() if isinstance(v, dict)} if isinstance(stored, dict) else {}
        if user_input is not None:
            hub_id = user_input.get(CONF_HUB)
            if hub_id and any(e.entry_id == hub_id for e in self._harmony_entries()):
                self._hub_id = hub_id
                return await self.async_step_hub()
            return self.async_create_entry(data={**self.config_entry.options, CONF_HUBS: self._hubs})
        entries = self._harmony_entries()
        schema: dict[Any, Any] = {}
        if entries:
            schema[vol.Optional(CONF_HUB)] = SelectSelector(SelectSelectorConfig(
                options=[SelectOptionDict(value=e.entry_id, label=e.title) for e in entries],
                mode=SelectSelectorMode.DROPDOWN,
            ))
        return self.async_show_form(
            step_id="init", data_schema=vol.Schema(schema), description_placeholders={"summary": self._summary()}
        )

    async def async_step_hub(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        hub_id = self._hub_id
        entry = next((e for e in self._harmony_entries() if e.entry_id == hub_id), None)
        if entry is None or self._hubs is None:
            return await self.async_step_init()
        if user_input is not None:
            self._hubs[entry.entry_id] = _clean(user_input)
            self._hub_id = None
            return await self.async_step_init()
        return self.async_show_form(
            step_id="hub",
            data_schema=self.add_suggested_values_to_schema(_SCHEMA, self._current(entry.entry_id)),
            description_placeholders={"hub": entry.title},
        )

    def _summary(self) -> str:
        manager = self._manager()
        if manager is None:
            return "-"
        lines = [f"{e.title}: {manager.overview(e)['status']}" for e in self._harmony_entries()]
        return "\n".join(lines) or "-"
