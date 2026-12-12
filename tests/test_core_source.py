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
