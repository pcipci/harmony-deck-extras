"""Mode detection, NG enrichment, diagnostics and the sensor, with a fake HTTP layer (no real hub)."""

import asyncio
import copy
import json
import sys
import types
from types import SimpleNamespace

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import get_diagnostics_for_config_entry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.harmony_deck_extras.core_source import CoreSource
from custom_components.harmony_deck_extras.manager import status_label
from custom_components.harmony_deck_extras.ng import enrich_config

DOMAIN = "harmony_deck_extras"
HOST = "192.0.2.10"
SECRET = "test-secret-value"
HEALTH = f"http://{HOST}:8089/health"
ACTIVITIES = f"http://{HOST}:8089/api/activities"

CORE = {
    "device": [{"id": "3", "label": "TV"}, {"id": "5", "label": "Receiver"}],
    "activity": [
        {"id": "-1", "label": "PowerOff", "fixit": {}},
        {"id": "1", "label": "Movie", "fixit": {"3": {"id": "3", "Power": "On", "Input": ""}}},
        {"id": "2", "label": "Music", "fixit": {"5": {"id": "5", "Power": "On", "Input": "Aux"}}},
    ],
}
NG = {"activities": [
    {"id": "4", "name": "movie", "deviceIds": ["3", "5"], "startSequence": [
        {"type": "Delay", "command": "", "deviceId": "0", "delay": 2000},
        {"type": "Command", "command": "InputHdmi2", "deviceId": "3"},
        {"type": "Command", "command": "InputCd", "deviceId": "5"},
        {"type": "Command", "command": "PowerOn", "deviceId": "5"},
    ]},
    {"id": "6", "name": "Music", "deviceIds": ["5"], "startSequence": [
        {"type": "Command", "command": "InputCd", "deviceId": "5"}]},
]}


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def _no_deck(monkeypatch):
    monkeypatch.setitem(sys.modules, "custom_components.harmony_deck", None)


def _harmony(hass, config=CORE, host=HOST):
    entry = MockConfigEntry(domain="harmony", title="Living room", data={"host": host} if host else {})
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(_client=SimpleNamespace(config=copy.deepcopy(config)))
    return entry


async def _setup(hass, token=SECRET, host="", options=None):
    harmony = _harmony(hass)
    entry = MockConfigEntry(domain=DOMAIN, title="Harmony Deck Extras", data={"token": token, "host": host},
                            options=options or {})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return harmony, entry


def _ng(mock, status=200):
    mock.get(HEALTH, json={"status": "ok", "service": "hub_daemon", "version": "4.0.0"})
    mock.get(ACTIVITIES, json=NG, status=status)


async def test_detects_ng(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    _ng(aioclient_mock)
    harmony, entry = await _setup(hass)
    assert entry.runtime_data.manager.states[harmony.entry_id].mode == "ng"
    assert hass.states.get("sensor.living_room_mode").state == "ng"


@pytest.mark.parametrize("kwargs", [
    {"exc": aiohttp.ClientConnectionError()},
    {"exc": asyncio.TimeoutError()},
    {"json": {"status": "ok"}},
    {"text": "<html>", "status": 404},
])
async def test_detects_logitech(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, kwargs):
    aioclient_mock.get(HEALTH, **kwargs)
    harmony, entry = await _setup(hass)
    assert entry.runtime_data.manager.states[harmony.entry_id].mode == "logitech"
    assert hass.states.get("sensor.living_room_mode").state == "logitech"
    assert aioclient_mock.call_count == 1          # no activity request on a Logitech hub


async def test_host_override(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    aioclient_mock.get("http://192.0.2.99:8089/health", json={"service": "hub_daemon"})
    aioclient_mock.get("http://192.0.2.99:8089/api/activities", json=NG)
    harmony = _harmony(hass)
    entry = MockConfigEntry(domain=DOMAIN, title="Harmony Deck Extras", data={},
                            options={"hubs": {harmony.entry_id: {"token": SECRET, "host": "192.0.2.99"}}})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data.manager.states[harmony.entry_id].mode == "ng"


async def test_shared_host_is_not_copied(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    _ng(aioclient_mock)
    harmony, entry = await _setup(hass, token=SECRET, host="192.0.2.99")
    assert entry.options["hubs"] == {harmony.entry_id: {"token": SECRET, "host": ""}}   # only the token
    assert entry.runtime_data.manager.states[harmony.entry_id].host == HOST            # the Harmony entry's address
    assert entry.runtime_data.manager.states[harmony.entry_id].mode == "ng"


async def test_enrichment_through_source(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    _ng(aioclient_mock)
    harmony, entry = await _setup(hass)
    original = harmony.runtime_data._client.config
    snapshot = copy.deepcopy(original)
    result = entry.runtime_data.source.hub_config(harmony)
    assert original == snapshot and result is not original              # the Core data is untouched
    movie = result["activity"][1]["fixit"]
    assert movie["3"]["Input"] == "Hdmi2"                               # filled (name match is case-insensitive)
    assert movie["5"] == {"id": "5", "Power": "On", "Input": "Cd"}      # device added
    assert result["activity"][2]["fixit"]["5"]["Input"] == "Aux"        # existing input is kept
    assert result["activity"][0]["fixit"] == {}


async def test_hub_config_makes_no_network(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    _ng(aioclient_mock)
    harmony, entry = await _setup(hass)
    calls = aioclient_mock.call_count
    for _ in range(5):
        entry.runtime_data.source.hub_config(harmony)
    assert aioclient_mock.call_count == calls


async def test_no_token_gives_original(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    _ng(aioclient_mock)
    harmony, entry = await _setup(hass, token="")
    state = entry.runtime_data.manager.states[harmony.entry_id]
    assert state.mode == "ng" and state.ng_status == "token_missing"
    assert entry.runtime_data.source.hub_config(harmony) is harmony.runtime_data._client.config
    assert [str(c[1]) for c in aioclient_mock.mock_calls] == [HEALTH]


async def test_unauthorized(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    aioclient_mock.get(HEALTH, json={"service": "hub_daemon"})
    aioclient_mock.get(ACTIVITIES, status=401, json={"ok": False, "error": "Unauthorized"})
    harmony, entry = await _setup(hass)
    assert entry.runtime_data.manager.states[harmony.entry_id].ng_status == "unauthorized"
    assert entry.runtime_data.source.hub_config(harmony) is harmony.runtime_data._client.config
    assert hass.states.get("sensor.living_room_mode").attributes["ng_status"] == "unauthorized"


async def test_token_is_sent_as_bearer_and_never_logged(hass, aioclient_mock, caplog):
    caplog.set_level("DEBUG")
    aioclient_mock.get(HEALTH, json={"service": "hub_daemon"})
    aioclient_mock.get(ACTIVITIES, exc=aiohttp.ClientConnectionError(SECRET))
    harmony, entry = await _setup(hass)
    assert entry.runtime_data.manager.states[harmony.entry_id].ng_status == "unreachable"
    assert SECRET not in caplog.text
    headers = aioclient_mock.mock_calls[-1][3]
    assert headers["Authorization"] == f"Bearer {SECRET}"


def test_unknown_structure_gives_original():
    ng = NG["activities"]
    for bad in (
        {"device": "x", "activity": []},
        {"device": [{"id": "3"}], "activity": [{"id": "1", "label": "Movie", "fixit": []}]},
        {"device": [{"id": "3"}], "activity": [{"id": "1", "label": "Movie", "fixit": {"3": "x"}}]},
    ):
        out, from_ng = enrich_config(bad, ng)
        assert out is bad and not from_ng
    cfg = copy.deepcopy(CORE)
    assert enrich_config(cfg, [{"name": "Movie", "deviceIds": "oops"}])[0] is cfg
    assert enrich_config(cfg, None)[0] is cfg
    assert enrich_config(cfg, ["junk", 1])[0] == cfg               # junk entries are skipped, never raise


def test_source_without_manager_is_unchanged():
    config = {"device": []}
    entry = SimpleNamespace(domain="harmony", runtime_data=SimpleNamespace(_client=SimpleNamespace(config=config)))
    assert CoreSource().hub_config(entry) is config


async def test_diagnostics_hide_token(hass, hass_client, aioclient_mock):
    _ng(aioclient_mock)
    harmony, entry = await _setup(hass)
    diag = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    text = json.dumps(diag)
    assert SECRET not in text and HOST not in text
    hub = diag["hubs"][0]
    assert hub["token"] == "***"
    assert hub["name"] == "Living room" and hub["mode"] == "ng" and hub["ng_status"] == "ok"
    assert hub["core_devices"] == 2 and hub["core_activities"] == 2
    movie = next(a for a in hub["activities"] if a["label"] == "Movie")
    assert {(d["label"], d["input"], d["source"]) for d in movie["devices"]} == {
        ("TV", "Hdmi2", "ng"), ("Receiver", "Cd", "ng")}
    music = next(a for a in hub["activities"] if a["label"] == "Music")
    assert music["devices"] == [{"label": "Receiver", "input": "Aux", "source": "core"}]


async def test_diagnostics_without_token(hass, hass_client, aioclient_mock):
    aioclient_mock.get(HEALTH, exc=aiohttp.ClientConnectionError())
    harmony, entry = await _setup(hass, token="")
    diag = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert diag["hubs"][0]["token"] == "not set" and diag["hubs"][0]["mode"] == "logitech"


async def test_sensor_attributes(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    _ng(aioclient_mock)
    await _setup(hass)
    state = hass.states.get("sensor.living_room_mode")
    assert state.state == "ng"
    a = state.attributes
    assert a["ng_status"] == "ok" and a["token_set"] is True
    assert a["activities"] == 2 and a["activities_with_input"] == 2 and a["last_success"]
    assert SECRET not in json.dumps(dict(a))


async def test_sensor_unknown_without_host(hass: HomeAssistant):
    harmony = _harmony(hass, host=None)
    entry = MockConfigEntry(domain=DOMAIN, title="x", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("sensor.living_room_mode").state == "unknown"


async def test_config_flow_creates_shared_fallback(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    aioclient_mock.get(HEALTH, exc=aiohttp.ClientConnectionError())
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"token": f" {SECRET} ", "host": ""})
    assert result["type"] == "create_entry" and result["data"] == {"token": SECRET, "host": ""}


async def test_options_flow_saves_on_single_submit(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    _ng(aioclient_mock)
    harmony, entry = await _setup(hass, token="")
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form" and result["step_id"] == "init"
    assert result["description_placeholders"]["summary"] == "Living room - token missing - token not set"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"Living room - access token": f" {SECRET} ", "Living room - address": "192.0.2.50"})
    assert result["type"] == "create_entry"
    assert entry.options["hubs"] == {harmony.entry_id: {"token": SECRET, "host": "192.0.2.50"}}


async def test_options_flow_prefills_and_clearing_deletes(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    _ng(aioclient_mock)
    harmony, entry = await _setup(hass, options={"other": 1})      # old shared token as fallback
    result = await hass.config_entries.options.async_init(entry.entry_id)
    suggested = {str(k): k.description["suggested_value"] for k in result["data_schema"].schema
                 if k.description and "suggested_value" in k.description}
    assert suggested["Living room - access token"] == SECRET and suggested["Living room - address"] == HOST
    assert "token set" in result["description_placeholders"]["summary"]
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"Living room - access token": "", "Living room - address": HOST})
    assert result["type"] == "create_entry"
    assert entry.options["hubs"] == {harmony.entry_id: {"token": "", "host": ""}}
    assert entry.options["other"] == 1
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["description_placeholders"]["summary"].endswith("token not set")


async def test_options_flow_without_hubs(hass: HomeAssistant):
    entry = MockConfigEntry(domain=DOMAIN, title="x", data={})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "init" and result["description_placeholders"]["summary"] == "-"
    assert not result["data_schema"].schema
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry"


@pytest.mark.parametrize(("mode", "status", "label"), [
    ("ng", "token_missing", "token missing"),
    ("ng", "ok", "ok"),
    ("ng", "unreachable", "not reachable"),
    ("ng", "mismatch", "data does not match (wrong address?)"),
    ("unknown", "inactive", "not reachable"),
    ("logitech", "inactive", "Logitech hub, no token needed"),
])
def test_status_label(mode, status, label):
    assert status_label(mode, status) == label


async def test_options_two_hubs_different_tokens(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    _ng(aioclient_mock)
    aioclient_mock.get("http://192.0.2.20:8089/health", exc=aiohttp.ClientConnectionError())
    harmony, entry = await _setup(hass, token="")
    second = MockConfigEntry(domain="harmony", title="Bedroom", data={"host": "192.0.2.20"})
    second.add_to_hass(hass)
    await entry.runtime_data.manager.async_refresh_modes()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["description_placeholders"]["summary"].splitlines() == [
        "Bedroom - Logitech hub, no token needed - token not set",
        "Living room - token missing - token not set"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"Bedroom - access token": "bed-test-value", "Living room - access token": SECRET, "Living room - address": "192.0.2.51"})
    assert result["type"] == "create_entry"
    assert entry.options["hubs"] == {
        second.entry_id: {"token": "bed-test-value", "host": ""},
        harmony.entry_id: {"token": SECRET, "host": "192.0.2.51"}}


async def test_per_hub_token_and_host(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    other_host, other_token = "192.0.2.21", "other-test-value"
    aioclient_mock.get(HEALTH, json={"service": "hub_daemon"})
    aioclient_mock.get(ACTIVITIES, json=NG)
    aioclient_mock.get(f"http://{other_host}:8089/health", json={"service": "hub_daemon"})
    aioclient_mock.get(f"http://{other_host}:8089/api/activities", status=401, json={})
    first = _harmony(hass)
    second = MockConfigEntry(domain="harmony", title="Bedroom", data={"host": "192.0.2.99"})
    second.add_to_hass(hass)
    entry = MockConfigEntry(domain=DOMAIN, title="Harmony Deck Extras", data={}, options={"hubs": {
        first.entry_id: {"token": SECRET, "host": ""},
        second.entry_id: {"token": other_token, "host": other_host},
    }})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    manager = entry.runtime_data.manager
    assert manager.token_for(first.entry_id) == SECRET and manager.token_for(second.entry_id) == other_token
    assert manager.states[first.entry_id].ng_status == "ok"
    assert manager.states[second.entry_id].host == other_host
    assert manager.states[second.entry_id].ng_status == "unauthorized"
    auth = {c[1].host: c[3].get("Authorization") for c in aioclient_mock.mock_calls if c[1].path == "/api/activities"}
    assert auth == {HOST: f"Bearer {SECRET}", other_host: f"Bearer {other_token}"}
    assert hass.states.get("sensor.living_room_mode").attributes["token_set"] is True


async def test_diagnostics_per_hub_token(hass, hass_client, aioclient_mock):
    aioclient_mock.get(HEALTH, exc=aiohttp.ClientConnectionError())
    aioclient_mock.get("http://192.0.2.21:8089/health", exc=aiohttp.ClientConnectionError())
    first = _harmony(hass)
    second = MockConfigEntry(domain="harmony", title="Bedroom", data={"host": "192.0.2.21"})
    second.add_to_hass(hass)
    entry = MockConfigEntry(domain=DOMAIN, title="Harmony Deck Extras", data={}, options={"hubs": {
        first.entry_id: {"token": SECRET, "host": ""}, second.entry_id: {"token": "", "host": ""}}})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    diag = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert {h["name"]: h["token"] for h in diag["hubs"]} == {"Living room": "***", "Bedroom": "not set"}
    assert SECRET not in json.dumps(diag)


async def test_migration_fallback_and_copy(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    _ng(aioclient_mock)
    harmony, entry = await _setup(hass, token=SECRET, host="")
    manager = entry.runtime_data.manager
    assert manager.token_for(harmony.entry_id) == SECRET                       # fallback works for any hub
    assert manager.token_for("unknown-hub-id") == SECRET
    assert entry.options["hubs"] == {harmony.entry_id: {"token": SECRET, "host": ""}}   # copied at setup


async def test_own_entry_beats_shared_fallback(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    _ng(aioclient_mock)
    harmony, entry = await _setup(hass, token=SECRET, options={"hubs": {}})
    manager = entry.runtime_data.manager
    assert manager.token_for(harmony.entry_id) == SECRET
    hass.config_entries.async_update_entry(
        entry, options={"hubs": {harmony.entry_id: {"token": "", "host": ""}}})
    assert manager.token_for(harmony.entry_id) == ""                           # an own (empty) entry wins
    assert manager.token_for("other") == SECRET                               # others still use the fallback


async def test_options_labels_are_hub_names_and_duplicates(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    _ng(aioclient_mock)
    aioclient_mock.get("http://192.0.2.20:8089/health", exc=aiohttp.ClientConnectionError())
    harmony, entry = await _setup(hass, token="")
    second = MockConfigEntry(domain="harmony", title="Living room", data={"host": "192.0.2.20"})
    second.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    keys = {str(k) for k in result["data_schema"].schema}
    assert keys == {
        f"Living room ({e.entry_id[:6]}) - {kind}" for e in (harmony, second) for kind in ("access token", "address")}
    k1 = f"Living room ({second.entry_id[:6]}) - access token"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {k1: "dup-test-value"})
    assert entry.options["hubs"][second.entry_id] == {"token": "dup-test-value", "host": ""}


async def test_per_hub_device_created(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    from homeassistant.helpers import device_registry as dr
    _ng(aioclient_mock)
    harmony, entry = await _setup(hass)
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, harmony.entry_id)})
    assert device is not None and device.name == "Living room"
    assert entry.entry_id in device.config_entries


INVENTORY = {"devices": [{"id": "3", "name": "Living TV", "bluetoothAddress": "AA:BB:CC:DD:EE:FF"},
                         {"id": "5", "name": "Amp 001122334455", "ip": "192.0.2.77"}]}
NG_DIAG = {"activities": [{"id": "4", "name": "Movie", "deviceIds": ["3", "5"], "authToken": "abc", "startSequence": [
    {"type": "Command", "command": "InputHdmi2", "deviceId": "3"},
    {"type": "Command", "command": "PowerOn", "deviceId": "5"},
    {"type": "Command", "command": "InputCd", "deviceId": "99"},
]}]}


async def _device_diag(hass, entry, harmony):
    from custom_components.harmony_deck_extras.diagnostics import async_get_device_diagnostics
    from homeassistant.helpers import device_registry as dr
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, harmony.entry_id)})
    return await async_get_device_diagnostics(hass, entry, device)


async def test_device_diagnostics_mapping_and_scrub(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    aioclient_mock.get(HEALTH, json={"service": "hub_daemon"})
    aioclient_mock.get(ACTIVITIES, json=NG_DIAG)
    aioclient_mock.get(f"http://{HOST}:8089/api/inventory", json=INVENTORY)
    harmony, entry = await _setup(hass)
    diag = await _device_diag(hass, entry, harmony)
    assert diag["mode"] == "ng" and diag["token"] == "***" and diag["name"] == "Living room"
    assert diag["live"]["activities"]["activities"][0]["authToken"] == "***"
    text = json.dumps(diag)
    for leak in (SECRET, "AA:BB:CC:DD:EE:FF", "001122334455", "192.0.2.77", HOST):
        assert leak not in text
    inv_call = [c for c in aioclient_mock.mock_calls if c[1].path == "/api/inventory"][0]
    assert inv_call[3]["Authorization"] == f"Bearer {SECRET}"
    movie = diag["mapping"]["activities"][0]
    assert movie["activity"] == "Movie" and movie["ng_activity_found"] is True
    tv, amp = movie["devices"]
    assert tv == {"ng_device_id": "3", "ng_device_name": "Living TV", "core_device_name": "TV", "input_found": True,
                  "startSequence_commands": [{"deviceId": "3", "command": "InputHdmi2"}]}
    assert amp["core_device_name"] == "Receiver" and amp["input_found"] is False
    assert amp["ng_device_name"] == "Amp [redacted]"
    assert {(i["command"], i["deviceId"]) for i in diag["mapping"]["ignored_commands"]} == {
        ("PowerOn", "5"), ("InputCd", "99")}
    assert diag["mapping"]["activities"][1]["ng_activity_found"] is False


async def test_device_diagnostics_without_token(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    aioclient_mock.get(HEALTH, json={"service": "hub_daemon"})
    harmony, entry = await _setup(hass, token="")
    diag = await _device_diag(hass, entry, harmony)
    assert diag["token"] == "not set" and diag["ng_status"] == "token_missing"
    assert diag["live"] == {"activities": "not fetched: no token set", "inventory": "not fetched: no token set"}
    assert diag["mapping"] == "not available: no token set"
    assert not [c for c in aioclient_mock.mock_calls if c[1].path.startswith("/api")]


def test_scrub():
    from custom_components.harmony_deck_extras.diagnostics import scrub
    out = scrub({"Password": "x", "a": ["aa-bb-cc-dd-ee-ff and 192.0.2.1", "hub.example.org", "ok Input2", "fe80::1"],
                 "00:11:22:33:44:55": 1})
    assert out == {"Password": "***", "a": ["[redacted] and [redacted]", "[redacted]", "ok Input2", "[redacted]"],
                   "[redacted]": 1}
