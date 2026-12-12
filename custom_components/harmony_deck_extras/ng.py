"""Pure helpers for Harmony NG hubs: URLs, health check parsing and the enrichment of the core configuration.

Nothing here does network access or touches Home Assistant, so every function can be tested on plain data.
"""

from __future__ import annotations

import copy
from typing import Any

from .const import NG_PORT

INPUT_PREFIX = "Input"
POWER_OFF_ACTIVITY = "-1"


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


def enrich_config(
    config: dict[str, Any], ng_activities: list[Any] | None
) -> tuple[dict[str, Any], set[tuple[str, str]]]:
    """(configuration with the NG inputs filled in, {(activity id, device id)} whose input came from NG).

    Returns a deep copy; the given configuration is never changed. Any unexpected structure gives the original
    object and an empty set.
    """
    if not ng_activities:
        return config, set()
    try:
        return _enrich(config, ng_activities)
    except Exception:  # noqa: BLE001 - unknown structure: leave the data alone
        return config, set()


def _enrich(config: dict[str, Any], ng_activities: list[Any]) -> tuple[dict[str, Any], set[tuple[str, str]]]:
    by_name: dict[str, dict[str, Any]] = {}
    for act in ng_activities:
        if isinstance(act, dict) and isinstance(act.get("name"), str):
            by_name.setdefault(act["name"].strip().casefold(), act)
    result = copy.deepcopy(config)
    devices = result.get("device")
    if not isinstance(devices, list):
        raise ValueError("no device list")
    known = {str(d["id"]) for d in devices if isinstance(d, dict) and "id" in d}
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
