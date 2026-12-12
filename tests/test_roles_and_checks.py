"""0.2.4: key roles per NG activity from Harmony Deck's heuristic, the check against swapped hub addresses, and
hubs that share one address (invented devices and addresses only)."""

import copy
import json
import sys
import types

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import get_diagnostics_for_config_entry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.harmony_deck_extras.ng import data_matches, enrich_config

from test_ng import ACTIVITIES, DOMAIN, HEALTH, HOST, SECRET, _harmony, _setup


def _dev(dev_id, label, *names):
    """A Core device with one control group whose functions carry the device id in their action (hub layout)."""
    functions = [{"name": n, "label": n, "action": json.dumps({"command": n, "type": "IRCommand", "deviceId": dev_id})} for n in names]
    return {"id": dev_id, "label": label, "controlGroup": [{"name": "All", "function": functions}]}


NAV = ("DirectionUp", "DirectionDown", "DirectionLeft", "DirectionRight", "OK")
CORE = {
    "device": [
        _dev("3", "TV", "VolumeUp", "VolumeDown", *NAV, "ChannelUp", "ChannelDown", "InputHdmi1"),
        _dev("7", "Disc player", *NAV, "Play", "Pause", "Stop"),
        _dev("5", "Bar", "VolumeUp", "VolumeDown", "Mute"),
    ],
    "activity": [
        {"id": "-1", "label": "PowerOff", "controlGroup": []},
        # the compatibility mode routes everything to the TV
        {"id": "1", "label": "Movie", "fixit": {}, "controlGroup": [
            {"name": "Volume", "function": [{"name": "VolumeUp", "action": json.dumps({"deviceId": "3"})}]},
            {"name": "NavigationBasic", "function": [{"name": "OK", "action": json.dumps({"deviceId": "3"})}]},
            {"name": "Other", "function": []},
        ]},
        {"id": "2", "label": "TV", "fixit": {}, "controlGroup": [
            {"name": "Volume", "function": [{"name": "VolumeUp", "action": json.dumps({"deviceId": "3"})}]}]},
        {"id": "8", "label": "Radio", "fixit": {}},
    ],
}
NG = {"activities": [
    {"id": "4", "name": "Movie", "deviceIds": ["3", "7", "5"], "startSequence": []},
    {"id": "6", "name": "TV", "deviceIds": ["3"], "startSequence": []},
    {"id": "9", "name": "Radio", "deviceIds": [], "startSequence": []},
]}


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    yield


@pytest.fixture
def fake_hub(monkeypatch):
    """A stand-in for harmony_deck.hub.suggest_roles: records its input, gives roles by a simple rule."""
    calls = []

    def suggest_roles(devices, meta=None):
        calls.append((dict(devices), meta))
        roles = {}
        for label, commands in devices.items():
            if "VolumeUp" in commands and "DirectionUp" not in commands:
                roles.setdefault("volume", label)
            if "Play" in commands:
                roles.setdefault("nav", label)
                roles.setdefault("transport", label)
        for label, commands in devices.items():
            if "VolumeUp" in commands:
                roles.setdefault("volume", label)
            if "ChannelUp" in commands:
                roles.setdefault("channel", label)
            if "DirectionUp" in commands:
                roles.setdefault("nav", label)
        return roles

    hub = types.ModuleType("custom_components.harmony_deck.hub")
    hub.suggest_roles = suggest_roles
    deck = types.ModuleType("custom_components.harmony_deck")
    deck.hub = hub
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck", deck)
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck.hub", hub)
    return calls


def _roles(activity):
    """{group name: {device ids}} like Harmony Deck reads them."""
    return {g["name"]: {json.loads(f["action"])["deviceId"] for f in g["function"]} for g in activity["controlGroup"]}


def test_roles_rewritten_from_the_ng_devices(fake_hub):
    original = copy.deepcopy(CORE)
    result, _ = enrich_config(CORE, NG["activities"])
    assert CORE == original                                            # deep copy, the Core data is untouched
    movie, tv, radio = result["activity"][1:]
    assert _roles(movie) == {"Other": set(), "Volume": {"5"}, "NavigationBasic": {"7"}, "Channel": {"3"}, "TransportBasic": {"7"}}
    # the functions are the device's own ones, the action keeps the hub layout (JSON text with deviceId)
    volume = next(g for g in movie["controlGroup"] if g["name"] == "Volume")
    assert [f["name"] for f in volume["function"]] == ["VolumeUp", "VolumeDown", "Mute"]
    assert json.loads(volume["function"][0]["action"]) == {"command": "VolumeUp", "type": "IRCommand", "deviceId": "5"}
    # only the devices of each NG activity, in the NG order, with name, commands and meta
    assert list(fake_hub[0][0]) == ["TV", "Disc player", "Bar"] and fake_hub[0][1] == {"TV": {}, "Disc player": {}, "Bar": {}}
    assert list(fake_hub[1][0]) == ["TV"]
    assert _roles(tv) == {"Volume": {"3"}, "NavigationBasic": {"3"}, "Channel": {"3"}}
    assert "controlGroup" not in radio                                 # no NG devices: left alone
    assert len(fake_hub) == 2


def test_without_suggest_roles_the_roles_stay(monkeypatch):
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck", None)     # Harmony Deck missing
    result, _ = enrich_config(CORE, NG["activities"])
    assert [a.get("controlGroup") for a in result["activity"]] == [a.get("controlGroup") for a in CORE["activity"]]
    old = types.ModuleType("custom_components.harmony_deck.hub")                  # Harmony Deck before 0.35
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck", types.ModuleType("custom_components.harmony_deck"))
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck.hub", old)
    result, _ = enrich_config(CORE, NG["activities"])
    assert result["activity"][1]["controlGroup"] == CORE["activity"][1]["controlGroup"]


def test_failing_suggest_roles_keeps_the_roles(fake_hub, monkeypatch):
    def broken(devices, meta=None):
        raise RuntimeError("changed")
    monkeypatch.setattr(sys.modules["custom_components.harmony_deck.hub"], "suggest_roles", broken)
    result, _ = enrich_config(CORE, NG["activities"])
    assert result is not CORE and result["activity"][1]["controlGroup"] == CORE["activity"][1]["controlGroup"]


def test_data_matches():
    acts = NG["activities"]
    assert data_matches(CORE, acts)
    assert data_matches(CORE, []) and data_matches(None, acts)
    other = [{"name": "Gaming", "deviceIds": ["3"]}, {"name": "Music", "deviceIds": ["5"]}, {"name": "Movie", "deviceIds": ["3"]}]
    assert not data_matches(CORE, other)                               # 1 of 3 names
    two_of_three = [{"name": "Gaming"}, {"name": "movie", "deviceIds": ["3"]}, {"name": "TV", "deviceIds": ["7"]}]
    assert data_matches(CORE, two_of_three)                            # 67 %, device ids known
    assert not data_matches(CORE, [{"name": "Movie", "deviceIds": ["91", "92", "3"]}, {"name": "TV", "deviceIds": ["93"]}])
    assert data_matches(CORE, [{"name": "PowerOff"}, {"name": "Movie", "deviceIds": ["3"]}])    # PowerOff not counted
    # enrich_config refuses data that does not match
    assert enrich_config(CORE, other) == (CORE, set())


SWAPPED = {"activities": [{"id": "1", "name": "Gaming", "deviceIds": ["91"]}, {"id": "2", "name": "Music", "deviceIds": ["92"]}]}


async def test_wrong_hub_data_is_not_applied(hass: HomeAssistant, hass_client, aioclient_mock: AiohttpClientMocker):
    aioclient_mock.get(HEALTH, json={"service": "hub_daemon"})
    aioclient_mock.get(ACTIVITIES, json=SWAPPED)
    monkey_config = copy.deepcopy(CORE)
    harmony = _harmony(hass, config=monkey_config)
    entry = MockConfigEntry(domain=DOMAIN, title="Harmony Deck Extras", data={"token": SECRET, "host": ""})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    manager = entry.runtime_data.manager
    assert manager.states[harmony.entry_id].ng_status == "mismatch"
    assert entry.runtime_data.source.hub_config(harmony) is harmony.runtime_data._client.config
    assert manager.overview(harmony)["status"] == "data does not match (wrong address?)"
    assert hass.states.get("sensor.living_room_mode").attributes["ng_status"] == "mismatch"
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["description_placeholders"]["summary"] == "Living room - data does not match (wrong address?) - token set"
    diag = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert diag["hubs"][0]["ng_status"] == "mismatch" and diag["hubs"][0]["status"].startswith("data does not match")


async def test_hubs_with_the_same_address_are_marked(hass: HomeAssistant, hass_client, aioclient_mock: AiohttpClientMocker):
    aioclient_mock.get(HEALTH, exc=aiohttp.ClientConnectionError())
    aioclient_mock.get("http://192.0.2.30:8089/health", exc=aiohttp.ClientConnectionError())
    first = _harmony(hass)
    second = MockConfigEntry(domain="harmony", title="Bedroom", data={"host": "192.0.2.30"})
    second.add_to_hass(hass)
    third = MockConfigEntry(domain="harmony", title="Office", data={"host": "192.0.2.31"})
    third.add_to_hass(hass)
    entry = MockConfigEntry(domain=DOMAIN, title="Harmony Deck Extras", data={}, options={"hubs": {
        second.entry_id: {"token": "", "host": HOST}}})            # an old copied address: the same hub twice
    entry.add_to_hass(hass)
    aioclient_mock.get("http://192.0.2.31:8089/health", exc=aiohttp.ClientConnectionError())
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["description_placeholders"]["summary"].splitlines() == [
        "Bedroom - Logitech hub, no token needed - token not set - same address as Living room",
        "Living room - Logitech hub, no token needed - token not set - same address as Bedroom",
        "Office - Logitech hub, no token needed - token not set"]
    diag = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert {h["name"]: h["same_address_as"] for h in diag["hubs"]} == {"Living room": ["Bedroom"], "Bedroom": ["Living room"], "Office": []}
    assert HOST not in json.dumps(diag)
