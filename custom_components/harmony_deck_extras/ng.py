"""Pure helpers for Harmony NG hubs: URLs, health check parsing and the enrichment of the core configuration.

Nothing here does network access or touches Home Assistant, so every function can be tested on plain data.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from typing import Any

from .const import NG_PORT

INPUT_PREFIX = "Input"
POWER_OFF_ACTIVITY = "-1"
POWER_OFF_NAME = "poweroff"
MATCH_SHARE = 0.6           # share of NG activity names (and of their device ids) that must be known to the Core data

# Role of Harmony Deck -> name of the activity control group that carries it. The layout is the one Harmony Deck reads
# (``harmony_deck.hub.activity_roles``): group "name", "function" entries whose "action" is a JSON text with "deviceId".
ROLE_GROUPS = {"volume": "Volume", "nav": "NavigationBasic", "channel": "Channel", "transport": "TransportBasic"}
# Every group name Harmony Deck maps to a role (``harmony_deck.hub.GROUP_ROLES``); these are replaced.
ROLE_GROUP_NAMES = frozenset({"Volume", "NavigationBasic", "NavigationDvd", "NavigationDVD", "Channel", "TransportBasic", "TransportExtended"})
ROLE_FUNCTIONS = {
    "volume": ("VolumeUp", "VolumeDown", "Mute"),
    "nav": ("DirectionUp", "DirectionDown", "DirectionLeft", "DirectionRight", "OK", "Select"),
    "channel": ("ChannelUp", "ChannelDown"),
    "transport": ("Play", "Pause", "Stop"),
}


def base_url(host: str | None) -> str | None:
    """``http://host:8089`` for a plain host name or address, else None."""
    if not isinstance(host, str):
        return None
    host = host.strip()
    if not host or any(c in host for c in "/@?# \t\r\n"):
        return None
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"          # IPv6 literal
    return f"http://{host}:{NG_PORT}"


def is_ng_health(payload: Any) -> bool:
    """True if the answer of ``/health`` is that of the NG hub daemon."""
    return isinstance(payload, dict) and payload.get("service") == "hub_daemon"


def _core_activities(config: Any) -> list[dict[str, Any]]:
    acts = config.get("activity") if isinstance(config, dict) else None
    if not isinstance(acts, list):
        return []
    return [a for a in acts if isinstance(a, dict) and str(a.get("id")) != POWER_OFF_ACTIVITY]


def _inputs_of(activity: dict[str, Any]) -> dict[str, str]:
    """{device id: input name} from the start sequence ("InputHdmi2" gives "Hdmi2"; the last step wins)."""
    result: dict[str, str] = {}
    steps = activity.get("startSequence")
    if not isinstance(steps, list):
        return result
    for step in steps:
        if not isinstance(step, dict) or step.get("type") != "Command":
            continue
        command = step.get("command")
        if not isinstance(command, str) or not command.startswith(INPUT_PREFIX) or len(command) <= len(INPUT_PREFIX):
            continue
        device = step.get("deviceId")
        if device is None:
            continue
        result[str(device)] = command[len(INPUT_PREFIX):]
    return result


def _ng_by_name(ng_activities: list[Any]) -> dict[str, dict[str, Any]]:
    by_name: dict[str, dict[str, Any]] = {}
    for act in ng_activities:
        if isinstance(act, dict) and isinstance(act.get("name"), str):
            by_name.setdefault(act["name"].strip().casefold(), act)
    return by_name


def data_matches(config: Any, ng_activities: list[Any] | None) -> bool:
    """False when the NG data seems to belong to another hub (for example two hubs with swapped addresses).

    At least ``MATCH_SHARE`` of the NG activity names must be Core activity labels, and of the device ids of the
    matched activities at least ``MATCH_SHARE`` must be Core devices. Without NG activities there is nothing to
    compare (True); without a usable Core configuration nothing can be applied anyway (True).
    """
    if not ng_activities:
        return True
    try:
        devices = config.get("device") if isinstance(config, dict) else None
        if not isinstance(devices, list):
            return True
        known = {str(d["id"]) for d in devices if isinstance(d, dict) and "id" in d}
        labels = {a["label"].strip().casefold() for a in _core_activities(config) if isinstance(a.get("label"), str)}
        names = [n for n in _ng_by_name(ng_activities) if n != POWER_OFF_NAME]
        if not names:
            return True
        matched = [n for n in names if n in labels]
        if len(matched) < MATCH_SHARE * len(names):
            return False
        by_name = _ng_by_name(ng_activities)
        ids = [str(i) for n in matched for i in (by_name[n].get("deviceIds") if isinstance(by_name[n].get("deviceIds"), list) else [])]
        return not ids or sum(1 for i in ids if i in known) >= MATCH_SHARE * len(ids)
    except Exception:  # noqa: BLE001 - unknown structure: enrich_config leaves it alone anyway
        return True


def _suggest_roles() -> Callable[..., dict[str, str]] | None:
    """``harmony_deck.hub.suggest_roles`` (Harmony Deck 0.35 or newer), else None: the roles are then left alone."""
    try:
        from custom_components.harmony_deck.hub import suggest_roles
    except ImportError:
        return None
    return suggest_roles


def _device_functions(device: dict[str, Any]) -> list[dict[str, Any]]:
    functions = []
    for group in device.get("controlGroup") or []:
        if isinstance(group, dict):
            functions.extend(f for f in group.get("function") or [] if isinstance(f, dict) and isinstance(f.get("name"), str))
    return functions


def _role_groups(core: dict[str, Any], devices: list[dict[str, Any]], suggest: Callable[..., dict[str, str]]) -> None:
    """Replace the role groups of one activity with the suggestion for its devices (in place, on the copy)."""
    by_label: dict[str, dict[str, Any]] = {}
    for device in devices:
        label = device.get("label")
        if isinstance(label, str) and label and label not in by_label:
            by_label[label] = device
    commands = {label: [f["name"] for f in _device_functions(d)] for label, d in by_label.items()}
    meta = {label: {k: str(d[k]) for k in ("manufacturer", "model", "type") if d.get(k)} for label, d in by_label.items()}
    try:
        roles = suggest(commands, meta)
    except Exception:  # noqa: BLE001 - a changed Harmony Deck: keep the roles of the Core data
        return
    groups = core.get("controlGroup")
    if groups is None:
        groups = []
    if not isinstance(groups, list):
        raise ValueError("controlGroup")
    kept = [g for g in groups if not (isinstance(g, dict) and g.get("name") in ROLE_GROUP_NAMES)]
    for role, group_name in ROLE_GROUPS.items():
        device = by_label.get(roles.get(role, ""))
        if device is None:
            continue
        dev = str(device["id"])
        wanted = {name.casefold() for name in ROLE_FUNCTIONS[role]}
        functions = [copy.deepcopy(f) for f in _device_functions(device) if f["name"].casefold() in wanted]
        for function in functions:
            function["action"] = json.dumps({**_action(function), "deviceId": dev})
        kept.append({"name": group_name, "function": functions})
    core["controlGroup"] = kept


def _action(function: dict[str, Any]) -> dict[str, Any]:
    action = function.get("action")
    if isinstance(action, str):
        try:
            action = json.loads(action)
        except ValueError:
            action = None
    return dict(action) if isinstance(action, dict) else {"command": function.get("name"), "type": "IRCommand"}


def enrich_config(
    config: dict[str, Any], ng_activities: list[Any] | None
) -> tuple[dict[str, Any], set[tuple[str, str]]]:
    """(configuration with the NG inputs filled in, {(activity id, device id)} whose input came from NG).

    For every activity found in the NG data, the key roles (control groups) are also rewritten from the devices of
    that NG activity with ``harmony_deck.hub.suggest_roles`` when Harmony Deck provides it. Returns a deep copy; the
    given configuration is never changed. Any unexpected structure, or NG data that does not match the Core data
    (``data_matches``), gives the original object and an empty set.
    """
    if not ng_activities or not data_matches(config, ng_activities):
        return config, set()
    try:
        return _enrich(config, ng_activities)
    except Exception:  # noqa: BLE001 - unknown structure: leave the data alone
        return config, set()


def _enrich(config: dict[str, Any], ng_activities: list[Any]) -> tuple[dict[str, Any], set[tuple[str, str]]]:
    by_name = _ng_by_name(ng_activities)
    suggest = _suggest_roles()
    result = copy.deepcopy(config)
    devices = result.get("device")
    if not isinstance(devices, list):
        raise ValueError("no device list")
    core_devices = {str(d["id"]): d for d in devices if isinstance(d, dict) and "id" in d}
    known = set(core_devices)
    from_ng: set[tuple[str, str]] = set()
    for core in _core_activities(result):
        label = core.get("label")
        ng = by_name.get(label.strip().casefold()) if isinstance(label, str) else None
        if ng is None:
            continue
        ids = ng.get("deviceIds")
        if not isinstance(ids, list):
            raise ValueError("deviceIds")
        inputs = _inputs_of(ng)
        fixit = core.setdefault("fixit", {})
        if not isinstance(fixit, dict):
            raise ValueError("fixit")
        act_id = str(core.get("id"))
        for raw_id in ids:
            dev = str(raw_id)
            if dev not in known:
                continue
            value = inputs.get(dev, "")
            current = fixit.get(dev)
            if current is None:
                fixit[dev] = {"id": dev, "Power": "On", "Input": value}
                if value:
                    from_ng.add((act_id, dev))
            elif isinstance(current, dict):
                if value and not current.get("Input"):
                    current["Input"] = value
                    from_ng.add((act_id, dev))
            else:
                raise ValueError("fixit entry")
        members = list(dict.fromkeys(str(i) for i in ids if str(i) in known))
        if suggest is not None and members:
            _role_groups(core, [core_devices[i] for i in members], suggest)
    return result, from_ng


def activity_overview(config: Any, from_ng: set[tuple[str, str]]) -> list[dict[str, Any]]:
    """[{label, devices: [{label, input, source}]}] for the devices that have an input (source "ng" or "core")."""
    devices = config.get("device") if isinstance(config, dict) else None
    names = {
        str(d.get("id")): str(d.get("label", ""))
        for d in (devices if isinstance(devices, list) else [])
        if isinstance(d, dict)
    }
    out: list[dict[str, Any]] = []
    for act in _core_activities(config):
        fixit = act.get("fixit")
        entries: list[dict[str, Any]] = []
        if isinstance(fixit, dict):
            for dev, data in fixit.items():
                value = data.get("Input") if isinstance(data, dict) else None
                if isinstance(value, str) and value:
                    entries.append({
                        "label": names.get(str(dev), str(dev)),
                        "input": value,
                        "source": "ng" if (str(act.get("id")), str(dev)) in from_ng else "core",
                    })
        out.append({"label": str(act.get("label", "")), "devices": entries})
    return out
