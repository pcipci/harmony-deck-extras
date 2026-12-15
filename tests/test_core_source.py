"""The core source reads the hub configuration only when every step is there."""

from types import SimpleNamespace

from custom_components.harmony_deck_extras.core_source import CoreSource


class _Broken:
    @property
    def _client(self):
        raise RuntimeError("changed")


def _entry(runtime_data, domain="harmony"):
    return SimpleNamespace(domain=domain, runtime_data=runtime_data)


def test_name():
    assert CoreSource.name == "core"


def test_reads_the_config():
    config = {"device": [], "activity": []}
    assert CoreSource().hub_config(_entry(SimpleNamespace(_client=SimpleNamespace(config=config)))) is config


def test_missing_or_changed_gives_none():
    src = CoreSource()
    assert src.hub_config(SimpleNamespace(domain="harmony")) is None                                  # no runtime_data
    assert src.hub_config(_entry(None)) is None
    assert src.hub_config(_entry(SimpleNamespace())) is None                                          # no _client
    assert src.hub_config(_entry(SimpleNamespace(_client=SimpleNamespace()))) is None                 # no config
    assert src.hub_config(_entry(SimpleNamespace(_client=SimpleNamespace(config=None)))) is None
    assert src.hub_config(_entry(SimpleNamespace(_client=SimpleNamespace(config=["not", "a", "dict"])))) is None
    assert src.hub_config(_entry(_Broken())) is None                                                  # failing attribute
    config = {"device": []}
    assert src.hub_config(_entry(SimpleNamespace(_client=SimpleNamespace(config=config)), domain="other")) is None
    assert src.hub_config(None) is None


# --- inside Home Assistant: sensor and diagnostics of the Core content ---------------------------------------------

import json  # noqa: E402
import sys  # noqa: E402

import pytest  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402
from pytest_homeassistant_custom_component.components.diagnostics import get_diagnostics_for_config_entry  # noqa: E402

DOMAIN = "harmony_deck_extras"
HOST = "192.0.2.10"
CORE = {
    "device": [{"id": "3", "label": "TV"}, {"id": "5", "label": "Receiver"}],
    "activity": [
        {"id": "-1", "label": "PowerOff", "fixit": {}},
        {"id": "1", "label": "Movie", "fixit": {"3": {"id": "3", "Power": "On", "Input": "Hdmi2"}}},
        {"id": "2", "label": "Music", "fixit": {"5": {"id": "5", "Power": "On", "Input": ""}}},
    ],
}


@pytest.fixture
def _ha(enable_custom_integrations, monkeypatch):
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck", None)       # Harmony Deck optional


def _harmony(hass, config=CORE, title="Living room"):
    entry = MockConfigEntry(domain="harmony", title=title, data={"host": HOST})
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(_client=SimpleNamespace(config=config))
    return entry


async def test_sensor_and_diagnostics_show_core_content(hass: HomeAssistant, hass_client, _ha):
    harmony = _harmony(hass)
    _harmony(hass, config=None, title="Bedroom")
    entry = MockConfigEntry(domain=DOMAIN, title="Harmony Deck Extras")
    entry.add_to_hass(hass)
    # the NG mode sensor of 0.2.x is removed
    old = er.async_get(hass).async_get_or_create("sensor", DOMAIN, f"{harmony.entry_id}_mode", config_entry=entry)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert er.async_get(hass).async_get(old.entity_id) is None
    state = hass.states.get("sensor.living_room_core_source")
    assert state.state == "readable"
    assert {k: state.attributes[k] for k in ("devices", "activities", "activities_with_input")} == {"devices": 2, "activities": 2, "activities_with_input": 1}
    assert "ng_status" not in state.attributes and "token_set" not in state.attributes
    assert hass.states.get("sensor.bedroom_core_source").state == "not_readable"
    diag = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert diag["ng_settings"] == "none"
    living = next(h for h in diag["hubs"] if h["name"] == "Living room")
    assert living["core_readable"] is True and living["core_devices"] == 2 and living["core_activities"] == 2
    assert living["activities"] == [{"label": "Movie", "devices": [{"label": "TV", "input": "Hdmi2"}]}, {"label": "Music", "devices": []}]
    assert HOST not in json.dumps(diag)
