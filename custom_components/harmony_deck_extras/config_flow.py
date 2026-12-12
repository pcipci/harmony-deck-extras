"""Config flow: optional token and host for Harmony NG hubs; the same two fields in the options."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import CONF_HOST, CONF_HUBS, CONF_TOKEN, DOMAIN, HARMONY_DOMAIN
from .manager import hub_setting

MAX_HUBS = 8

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
    """One form: token and address per Harmony entry (numbered), saved on submit."""

    def _manager(self) -> Any:
        return getattr(getattr(self.config_entry, "runtime_data", None), "manager", None)

    def _harmony_entries(self) -> list[ConfigEntry]:
        entries = sorted(self.hass.config_entries.async_entries(HARMONY_DOMAIN), key=lambda e: (e.title.casefold(), e.entry_id))
        return entries[:MAX_HUBS]

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entries = self._harmony_entries()
        if user_input is not None:
            stored = self.config_entry.options.get(CONF_HUBS)
            hubs = {k: dict(v) for k, v in stored.items() if isinstance(v, dict)} if isinstance(stored, dict) else {}
            for i, entry in enumerate(entries, 1):
                hubs[entry.entry_id] = {
                    CONF_TOKEN: str(user_input.get(f"{CONF_TOKEN}_{i}") or "").strip(),
                    CONF_HOST: str(user_input.get(f"{CONF_HOST}_{i}") or "").strip(),
                }
            return self.async_create_entry(data={**self.config_entry.options, CONF_HUBS: hubs})
        schema: dict[Any, Any] = {}
        values: dict[str, str] = {}
        for i, entry in enumerate(entries, 1):
            schema[vol.Optional(f"{CONF_TOKEN}_{i}")] = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
            schema[vol.Optional(f"{CONF_HOST}_{i}")] = TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT))
            values[f"{CONF_TOKEN}_{i}"] = hub_setting(self.config_entry, entry.entry_id, CONF_TOKEN)
            values[f"{CONF_HOST}_{i}"] = hub_setting(self.config_entry, entry.entry_id, CONF_HOST)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(vol.Schema(schema), values),
            description_placeholders={"summary": self._summary(entries)},
        )

    def _summary(self, entries: list[ConfigEntry]) -> str:
        manager = self._manager()
        lines = []
        for i, e in enumerate(entries, 1):
            status = manager.overview(e)["status"] if manager is not None else "unknown"
            token = "token set" if hub_setting(self.config_entry, e.entry_id, CONF_TOKEN) else "token not set"
            lines.append(f"{i}: {e.title} - {status} - {token}")
        return "\n".join(lines) or "-"
