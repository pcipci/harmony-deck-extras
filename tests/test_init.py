"""Setup registers the core source with Harmony Deck, unload removes it; without Harmony Deck nothing breaks."""

import sys
import types

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.harmony_deck_extras.core_source import CoreSource

DOMAIN = "harmony_deck_extras"
KEY = "harmony_deck_sources"


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    yield


@pytest.fixture
def fake_deck(monkeypatch):
    """A stand-in for harmony_deck.sources (same functions, same hass.data key)."""
    sources = types.ModuleType("custom_components.harmony_deck.sources")
    sources.register_source = lambda hass, src: hass.data.setdefault(KEY, []).append(src)
    sources.unregister_source = lambda hass, src: hass.data.setdefault(KEY, []).remove(src)
    deck = types.ModuleType("custom_components.harmony_deck")
    deck.sources = sources
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck", deck)
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck.sources", sources)
    return sources


async def test_register_and_unregister(hass: HomeAssistant, fake_deck):
    entry = MockConfigEntry(domain=DOMAIN, title="Harmony Deck Extras")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert [type(s) for s in hass.data[KEY]] == [CoreSource] and hass.data[KEY][0].name == "core"
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass.data[KEY] == []


async def test_without_harmony_deck(hass: HomeAssistant, monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck", None)     # import fails
    entry = MockConfigEntry(domain=DOMAIN, title="Harmony Deck Extras")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert "Harmony Deck is not installed" in caplog.text
    assert KEY not in hass.data
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_config_flow_single_step(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] == "form" and result["step_id"] == "user" and list(result["data_schema"].schema) == []
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry" and result["title"] == "Harmony Deck Extras" and result["data"] == {}
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] == "abort"


async def test_no_options_flow(hass: HomeAssistant, fake_deck):
    from custom_components.harmony_deck_extras.config_flow import HarmonyDeckExtrasConfigFlow

    entry = MockConfigEntry(domain=DOMAIN, title="Harmony Deck Extras")
    entry.add_to_hass(hass)
    assert not HarmonyDeckExtrasConfigFlow.async_supports_options_flow(entry)
