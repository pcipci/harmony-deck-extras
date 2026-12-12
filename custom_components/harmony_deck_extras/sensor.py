"""One diagnostic sensor per Harmony config entry: the mode of the hub (logitech, ng or unknown)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, MODE_UNKNOWN, MODES, SIGNAL_UPDATED


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    manager = entry.runtime_data.manager
    known: set[str] = set()

    @callback
    def _add_missing() -> None:
        manager.sync_entries()
        new = [e for e in manager.harmony_entries() if e.entry_id not in known]
        known.update(e.entry_id for e in new)
        async_add_entities([ModeSensor(manager, e) for e in new])

    _add_missing()
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_UPDATED, _add_missing))


class ModeSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "mode"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = MODES

    def __init__(self, manager: Any, harmony_entry: ConfigEntry) -> None:
        self._manager = manager
        self._harmony_entry = harmony_entry
        self._attr_unique_id = f"{harmony_entry.entry_id}_mode"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, harmony_entry.entry_id)}, name=harmony_entry.title, model="Harmony hub"
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self.async_write_ha_state))

    @property
    def available(self) -> bool:
        return self._harmony_entry.entry_id in self._manager.states

    @property
    def native_value(self) -> str:
        state = self._manager.states.get(self._harmony_entry.entry_id)
        return state.mode if state else MODE_UNKNOWN

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        o = self._manager.overview(self._harmony_entry)
        return {
            "ng_status": o["ng_status"],
            "token_set": o["token_set"],
            "activities": o["activities"],
            "activities_with_input": o["activities_with_input"],
            "last_success": o["last_success"],
        }
