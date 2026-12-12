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


def option_keys(entries: list[ConfigEntry]) -> dict[str, tuple[str, str]]:
    """{harmony entry id: (token key, address key)}; the keys are the labels HA shows (no translation exists).

    Built from the hub title; a title that occurs more than once gets the start of the entry id appended.
    """
    titles = [(e.title or e.data.get("host") or e.entry_id).strip() for e in entries]
    keys: dict[str, tuple[str, str]] = {}
    for e, title in zip(entries, titles):
        label = f"{title} ({e.entry_id[:6]})" if titles.count(title) > 1 else title
        keys[e.entry_id] = (f"{label} - access token", f"{label} - address")
    return keys


def _harmony_host(entry: ConfigEntry) -> str:
    host = entry.data.get(CONF_HOST)
    return host.strip() if isinstance(host, str) else ""


class HarmonyDeckExtrasOptionsFlow(OptionsFlow):
    """One form: token and address per Harmony entry (labelled with the hub name), saved on submit."""

    def _manager(self) -> Any:
        return getattr(getattr(self.config_entry, "runtime_data", None), "manager", None)

    def _harmony_entries(self) -> list[ConfigEntry]:
        entries = sorted(self.hass.config_entries.async_entries(HARMONY_DOMAIN), key=lambda e: (e.title.casefold(), e.entry_id))
        return entries[:MAX_HUBS]

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entries = self._harmony_entries()
        keys = option_keys(entries)
        if user_input is not None:
            stored = self.config_entry.options.get(CONF_HUBS)
            hubs = {k: dict(v) for k, v in stored.items() if isinstance(v, dict)} if isinstance(stored, dict) else {}
            for entry in entries:
                token_key, host_key = keys[entry.entry_id]
                host = str(user_input.get(host_key) or "").strip()
                if host == _harmony_host(entry):
                    host = ""           # same as the Harmony integration: no override
                hubs[entry.entry_id] = {CONF_TOKEN: str(user_input.get(token_key) or "").strip(), CONF_HOST: host}
            return self.async_create_entry(data={**self.config_entry.options, CONF_HUBS: hubs})
        schema: dict[Any, Any] = {}
        values: dict[str, str] = {}
        for entry in entries:
            token_key, host_key = keys[entry.entry_id]
            schema[vol.Optional(token_key)] = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
            schema[vol.Optional(host_key)] = TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT))
            values[token_key] = hub_setting(self.config_entry, entry.entry_id, CONF_TOKEN)
            values[host_key] = hub_setting(self.config_entry, entry.entry_id, CONF_HOST) or _harmony_host(entry)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(vol.Schema(schema), values),
            description_placeholders={"summary": self._summary(entries)},
        )

    def _summary(self, entries: list[ConfigEntry]) -> str:
        manager = self._manager()
        lines = []
        for e in entries:
            overview = manager.overview(e) if manager is not None else {}
            status = overview.get("status", "unknown")
            token = "token set" if hub_setting(self.config_entry, e.entry_id, CONF_TOKEN) else "token not set"
            line = f"{e.title} - {status} - {token}"
            same = overview.get("same_address_as")
            if same:
                line += f" - same address as {', '.join(same)}"
            lines.append(line)
        return "\n".join(lines) or "-"
