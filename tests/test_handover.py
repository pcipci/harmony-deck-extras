"""0.3.0: the NG settings of 0.2.x are handed over to Harmony Deck once (``hubsettings.async_import_ng``) and then
deleted here; without a suitable Harmony Deck they stay and one warning is logged. Invented data only."""

from __future__ import annotations

import json
import logging
import sys
import types

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import get_diagnostics_for_config_entry

from custom_components.harmony_deck_extras.handover import DECK_REQUIRED

DOMAIN = "harmony_deck_extras"
KEY = "harmony_deck_sources"
TOKEN = "pat_TESTTOKEN123"
TOKEN_2 = "pat_TESTTOKEN456"
HOST = "192.0.2.10"
HOST_2 = "192.0.2.20"


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    yield


def _install_deck(monkeypatch, *, importer=True, result=None, error=None):
    """Stand-ins for harmony_deck.sources and (with ``importer``) harmony_deck.hubsettings.async_import_ng."""
    calls: list[dict] = []
    deck = types.ModuleType("custom_components.harmony_deck")
    deck.__path__ = []                                  # a package, so submodules can be imported
    sources = types.ModuleType("custom_components.harmony_deck.sources")
    sources.register_source = lambda hass, src: hass.data.setdefault(KEY, []).append(src)
    sources.unregister_source = lambda hass, src: hass.data.setdefault(KEY, []).remove(src)
    hubsettings = types.ModuleType("custom_components.harmony_deck.hubsettings")
    if importer:
        def async_import_ng(hass, hubs):
            calls.append(json.loads(json.dumps(hubs)))
            if error is not None:
                raise error
            return len(hubs) if result is None else result
        hubsettings.async_import_ng = async_import_ng
    deck.sources, deck.hubsettings = sources, hubsettings
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck", deck)
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck.sources", sources)
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck.hubsettings", hubsettings)
    return calls


def _hubs(hass, n=2):
    out = []
    for i, host in enumerate((HOST, HOST_2)[:n]):
        entry = MockConfigEntry(domain="harmony", title=f"Hub {i}", data={"host": host})
        entry.add_to_hass(hass)
        out.append(entry)
    return out


def _deck_entry(hass):
    MockConfigEntry(domain="harmony_deck", title="Harmony Deck").add_to_hass(hass)


async def _start(hass, data=None, options=None):
    entry = MockConfigEntry(domain=DOMAIN, title="Harmony Deck Extras", data=data or {}, options=options or {})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _no_secret(caplog):
    text = caplog.text + "\n".join(r.getMessage() for r in caplog.records)
    assert TOKEN not in text and TOKEN_2 not in text and HOST not in text and HOST_2 not in text


async def test_handed_over_once_and_deleted(hass: HomeAssistant, hass_client, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    calls = _install_deck(monkeypatch)
    a, b = _hubs(hass)
    _deck_entry(hass)
    entry = await _start(hass, data={"token": "", "host": ""}, options={"keep": 1, "hubs": {
        a.entry_id: {"token": f" {TOKEN} ", "host": HOST},
        b.entry_id: {"token": "", "host": HOST_2},           # no token: not handed over
    }})
    assert calls == [{a.entry_id: {"token": TOKEN, "host": HOST}}]
    assert entry.options == {"keep": 1} and entry.data == {}
    assert [type(s).__name__ for s in hass.data[KEY]] == ["CoreSource"]
    # a reload or restart hands nothing over again
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(calls) == 1
    diag = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert diag["ng_settings"] == "none" and TOKEN not in json.dumps(diag)
    assert "handed over to Harmony Deck" in caplog.text
    _no_secret(caplog)


async def test_shared_token_of_020_goes_to_hubs_without_own_entry(hass: HomeAssistant, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    calls = _install_deck(monkeypatch, result=0)            # Harmony Deck had both already: nothing new there
    a, b = _hubs(hass)
    _deck_entry(hass)
    entry = await _start(hass, data={"token": TOKEN, "host": HOST}, options={"hubs": {b.entry_id: {"token": TOKEN_2, "host": ""}}})
    assert calls == [{b.entry_id: {"token": TOKEN_2, "host": ""}, a.entry_id: {"token": TOKEN, "host": ""}}]
    assert entry.data == {} and entry.options == {}
    _no_secret(caplog)


async def test_kept_when_deck_lacks_the_function(hass: HomeAssistant, hass_client, monkeypatch, caplog):
    calls = _install_deck(monkeypatch, importer=False)       # Harmony Deck older than 0.40
    a, _ = _hubs(hass)
    _deck_entry(hass)
    options = {"hubs": {a.entry_id: {"token": TOKEN, "host": ""}}}
    entry = await _start(hass, data={"token": TOKEN_2, "host": ""}, options=options)
    assert calls == [] and entry.options == options and entry.data == {"token": TOKEN_2, "host": ""}
    assert caplog.text.count(DECK_REQUIRED) == 1
    assert hass.data[KEY]                                    # the core source still works
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert caplog.text.count(DECK_REQUIRED) == 1            # warned once
    diag = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert diag["ng_settings"] == "kept" and TOKEN not in json.dumps(diag)
    _no_secret(caplog)


async def test_kept_without_deck(hass: HomeAssistant, monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck", None)
    a, _ = _hubs(hass)
    options = {"hubs": {a.entry_id: {"token": TOKEN, "host": HOST}}}
    entry = await _start(hass, options=options)
    assert entry.options == options
    assert DECK_REQUIRED in caplog.text and "Harmony Deck is not installed" in caplog.text
    _no_secret(caplog)


async def test_kept_when_deck_not_set_up_or_failing(hass: HomeAssistant, monkeypatch, caplog):
    calls = _install_deck(monkeypatch)
    a, _ = _hubs(hass)
    options = {"hubs": {a.entry_id: {"token": TOKEN, "host": ""}}}
    entry = await _start(hass, options=options)               # no Harmony Deck entry: nothing to store into
    assert calls == [] and entry.options == options and DECK_REQUIRED in caplog.text
    await hass.config_entries.async_unload(entry.entry_id)

    calls = _install_deck(monkeypatch, error=RuntimeError(f"boom {TOKEN}"))
    _deck_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert len(calls) == 1 and entry.options == options
    assert "hand-over of the Harmony NG settings failed (RuntimeError)" in caplog.text
    _no_secret(caplog)


async def test_leftovers_without_token_are_deleted_without_deck(hass: HomeAssistant, monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck", None)
    a, _ = _hubs(hass)
    entry = await _start(hass, data={"token": "", "host": ""}, options={"hubs": {a.entry_id: {"token": "", "host": ""}}})
    assert entry.options == {} and entry.data == {}
    assert DECK_REQUIRED not in caplog.text


async def test_async_importer_is_awaited(hass: HomeAssistant, monkeypatch):
    calls = _install_deck(monkeypatch)
    hubsettings = sys.modules["custom_components.harmony_deck.hubsettings"]
    sync = hubsettings.async_import_ng

    async def async_import_ng(hass, hubs):
        return sync(hass, hubs)

    hubsettings.async_import_ng = async_import_ng
    a, _ = _hubs(hass)
    _deck_entry(hass)
    entry = await _start(hass, options={"hubs": {a.entry_id: {"token": TOKEN, "host": ""}}})
    assert len(calls) == 1 and entry.options == {}
