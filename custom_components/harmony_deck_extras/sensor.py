"""One diagnostic sensor per Harmony config entry: whether the core source can read the hub configuration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, HARMONY_DOMAIN
from .core_source import overview

STATES = ["readable", "not_readable"]
OLD_SUFFIX = "_mode"            # the NG mode sensor of 0.2.x


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    registry = er.async_get(hass)
    for old in er.async_entries_for_config_entry(registry, entry.entry_id):
        if old.domain == "sensor" and old.unique_id.endswith(OLD_SUFFIX):
            registry.async_remove(old.entity_id)
    async_add_entities([CoreSensor(e) for e in hass.config_entries.async_entries(HARMONY_DOMAIN)])


class CoreSensor(SensorEntity):
    """Reads memory only; polled at the default sensor interval."""

    _attr_has_entity_name = True
    _attr_translation_key = "core"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATES

    def __init__(self, harmony_entry: ConfigEntry) -> None:
        self._harmony_id = harmony_entry.entry_id
        self._attr_unique_id = f"{harmony_entry.entry_id}_core"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, harmony_entry.entry_id)}, name=harmony_entry.title, model="Harmony hub"
        )

    def _entry(self) -> ConfigEntry | None:
        return self.hass.config_entries.async_get_entry(self._harmony_id)

    @property
    def available(self) -> bool:
        return self._entry() is not None

    @property
    def native_value(self) -> str:
        entry = self._entry()
        return "readable" if entry is not None and overview(entry)["readable"] else "not_readable"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        entry = self._entry()
        if entry is None:
            return {}
        o = overview(entry)
        return {"devices": o["devices"], "activities": o["activities"], "activities_with_input": o["activities_with_input"]}
