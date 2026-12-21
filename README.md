# Harmony Deck Extras

An optional add-on for [Harmony Deck](https://github.com/pcipci/harmony-deck), **only for original Logitech
Harmony hubs**.

Harmony Deck works on its own with public data: the activities of the Harmony remote entity and the devices and
commands from the `harmony_<id>.conf` file. Which device gets the volume, navigation, channel and playback keys in
an activity is guessed from the command names, and you can change it in the card's settings (key routing).

Harmony Deck Extras adds a **core source**: it reads the hub configuration that the Harmony integration of Home
Assistant keeps in memory and offers it to Harmony Deck. With it, the card knows the exact key routing of every
activity, which devices and inputs an activity switches on, and the maker and model of each device.

## Harmony NG hubs: now in Harmony Deck

Since 0.3.0 Harmony Deck Extras no longer talks to Harmony NG hubs. Harmony Deck (0.40 or newer) detects them and
reads their data itself; token and address are set there: **Harmony Deck > Settings > Hub > room > Connection**.
Harmony Deck asks the core source only for hubs that are not NG hubs, so nothing is filled in twice.

Tokens that were entered in Harmony Deck Extras 0.2.x are **not** taken over: enter them again in Harmony Deck. The old
values in the options of this integration are no longer used.

## Please note

- This data is internal to the Harmony integration, not a public interface of Home Assistant. An update of Home
  Assistant may change it at any time, **without warning and without guarantee**. If that happens, nothing breaks:
  Harmony Deck falls back to its public data and your own key routing.
- The Core data is read from internals of the Harmony integration (`runtime_data._client.config`). If they change,
  the core source gives nothing and Harmony Deck uses its public data.
- Your choices in the card's key routing always win over the core source.
- Harmony Deck Extras makes no network requests and has nothing to configure.
- This integration is not listed in the HACS catalog.

## What you can see

- **Sensor** "Core source" per Harmony hub (diagnostic): `readable` or `not_readable`, with the attributes `devices`,
  `activities` and `activities_with_input`. It replaces the "Mode" sensor of 0.2.x, which is removed.
- **Diagnostics download** of the integration: per hub whether the Core data is readable, the number of devices and
  activities, and for each activity the devices with their input. No addresses.

## Installation

1. Install Harmony Deck first (0.32.0 or newer for the core source; 0.40.0 or newer for Harmony NG hubs).
2. HACS > Integrations > menu > *Custom repositories*: add `https://github.com/pcipci/harmony-deck-extras`,
   category *Integration*, then install **Harmony Deck Extras**.
3. Restart Home Assistant.
4. Settings > Devices & services > *Add integration* > **Harmony Deck Extras**.

To stop using it, remove the integration; Harmony Deck keeps working with its public data.

## License

MIT
