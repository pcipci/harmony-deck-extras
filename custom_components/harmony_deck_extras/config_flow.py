"""Config flow: optional token and host for Harmony NG hubs; the same two fields in the options."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .const import CONF_HOST, CONF_TOKEN, DOMAIN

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
    """Change token and host; the first page summarizes what was read from each hub."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=_clean(user_input))
        entry = self.config_entry
        current = {k: entry.options.get(k, entry.data.get(k, "")) for k in (CONF_TOKEN, CONF_HOST)}
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(_SCHEMA, current),
            description_placeholders={"summary": self._summary()},
        )

    def _summary(self) -> str:
        data = getattr(self.config_entry, "runtime_data", None)
        manager = getattr(data, "manager", None)
        if manager is None:
            return "-"
        lines = []
        for harmony_entry in manager.harmony_entries():
            o = manager.overview(harmony_entry)
            lines.append(
                f"{o['name']}: {o['mode']}, {o['activities']} activities, "
                f"with input {o['activities_with_input']}/{o['activities']}, {o['ng_status']}"
            )
        return "\n".join(lines) or "-"
