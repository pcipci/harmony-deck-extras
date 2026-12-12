# Harmony Deck Extras

An optional add-on for [Harmony Deck](https://github.com/pcipci/harmony-deck).

Harmony Deck works on its own with public data: the activities of the Harmony remote entity and the devices and
commands from the `harmony_<id>.conf` file. Which device gets the volume, navigation, channel and playback keys in
an activity is guessed from the command names, and you can change it in the card's settings (key routing).

Harmony Deck Extras adds a **core source**: it reads the hub configuration that the Harmony integration of Home
Assistant keeps in memory and offers it to Harmony Deck. With it, the card knows the exact key routing of every
activity, which devices and inputs an activity switches on, and the maker and model of each device.

## Please note

- This data is internal to the Harmony integration, not a public interface of Home Assistant. An update of Home
  Assistant may change it at any time, **without warning and without guarantee**. If that happens, nothing breaks:
  Harmony Deck falls back to its public data and your own key routing.
- Your choices in the card's key routing always win over the core source.
- This integration is not listed in the HACS catalog.

## Installation

1. Install Harmony Deck first.
2. HACS > Integrations > menu > *Custom repositories*: add `https://github.com/pcipci/harmony-deck-extras`,
   category *Integration*, then install **Harmony Deck Extras**.
3. Restart Home Assistant.
4. Settings > Devices & services > *Add integration* > **Harmony Deck Extras**, confirm.

To stop using it, remove the integration; Harmony Deck keeps working with its public data.

## License

MIT
