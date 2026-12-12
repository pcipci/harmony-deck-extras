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
- The Core data is read from internals of the Harmony integration (`runtime_data._client.config`). If they change,
  the core source gives nothing and Harmony Deck uses its public data.
- Your choices in the card's key routing always win over the core source.
- This integration is not listed in the HACS catalog.

## Hub modes: Logitech and Harmony NG

Harmony Deck Extras checks every Harmony config entry (`GET http://<hub>:8089/health`, 3 s timeout, at setup and
every 10 minutes, in the background):

- **logitech**: a hub with the Logitech firmware (the port does not answer). The Core configuration is offered
  unchanged.
- **ng**: a hub running [Harmony NG](https://github.com/iranl/harmony-ng) in compatibility mode. There the inputs
  of the Core configuration are empty. With an access token, Harmony Deck Extras reads the activities from the NG
  interface (every 5 minutes) and fills the inputs (`InputHdmi2` becomes `Hdmi2`) into a copy of the Core
  configuration. Devices that the Core mode omits from an activity are added. Inputs that the Core configuration
  already has are kept, and the data of the Harmony integration itself is never changed. Activities are matched by
  name.
- **Key roles on NG hubs** (0.2.4, needs Harmony Deck 0.35 or newer): the compatibility mode does not report which
  device gets the volume, navigation, channel and playback keys. For every activity found in the NG data, the copy
  gets roles worked out from the devices of that NG activity and their commands (Harmony Deck's `suggest_roles`:
  volume to the amplifier/soundbar, navigation and playback to the player, channels to a SAT/cable box, else the
  TV). Your own key routing in the card still wins. Logitech hubs keep their real routing; with an older Harmony
  Deck the roles are left as they are.
- **Check against swapped addresses** (0.2.4): NG data is only applied when at least 60 % of the NG activity names
  are activities of the Harmony entry and at least 60 % of their device ids are known devices. Otherwise the status
  is `data does not match (wrong address?)` and nothing is added. Hubs whose address is the same as another hub's
  are marked in *Configure* ("same address as ...").

Without a token, or when the token is rejected, nothing is added; the sensor and the diagnostics show why.

### Access token

1. Open the web interface of the hub, go to *Users* and create a personal access token. The role *user* is enough.
2. In Home Assistant: Settings > Devices & services > Harmony Deck Extras > *Configure*. One form lists every hub
   (with its status and whether a token is set); the fields are named after the hub ("<hub name> - access token",
   "<hub name> - address"; a repeated name gets the start of the entry id appended). Enter the token of each hub
   and submit. Everything is saved on submit. A saved token shows as dots; to delete it, empty the field
   and submit.
3. *Address* is filled in with the address of the Harmony integration; change it only if that one is wrong. If it
   is unchanged, nothing is stored as an override.

Every Harmony NG hub has its own token, so token and address are stored **per hub** (`options["hubs"][<Harmony
entry id>]`). Status per hub: `token missing`, `ok`, `not reachable`, `token rejected`, `data does not match (wrong
address?)` or `Logitech hub, no token needed`. A token entered in version 0.2.0 or when adding the integration is
used for every hub that has no settings of its own yet, and is copied to the hubs at setup. An address entered there
is not copied (since 0.2.4): each hub uses the address of its Harmony entry unless you enter its own.

### What you can see

- **Sensor** "Mode" per Harmony entry (diagnostic): `logitech`, `ng` or `unknown`, with the attributes `ng_status`,
  `token_set`, `activities`, `activities_with_input` and `last_success`.
- **Diagnostics download** of the integration: per hub the mode, the status of the NG query, the number of devices
  and activities, and for each activity the devices with their input and where it came from (`ng` or `core`).
- **Device diagnostics** (Settings > Devices & services > the hub device of Harmony Deck Extras > *Download
  diagnostics*): one device per Harmony hub. It shows that hub only: mode, NG status, token (`***` or `not set`), the
  raw NG data fetched live (`/api/activities`, `/api/inventory`, 10 s timeout, with the hub's token; not fetched
  for a non-NG hub or without a token, with the reason), and a mapping per activity: NG device id and name,
  Core device name, whether an input was found, the `startSequence` commands, and the commands that were ignored
  (not starting with `Input`, or device unknown in the Core configuration). Everything is scrubbed first: keys such
  as token, password, secret or authorization, Bluetooth/MAC addresses, IP addresses and host names are replaced.
- **Configure** lists every hub with its status and is one form to set or delete token and address per hub (up to 8 hubs).

### Privacy

The token is stored only in the config entry of Home Assistant. It is sent only to the hub as an `Authorization`
header, and it is never written to the log, the diagnostics (shown per hub as `***`, or `not set`) or the sensor. The integration diagnostics contain
no addresses and no command lists; the device diagnostics contain command lists, but scrubbed (see above).

## Installation

1. Install Harmony Deck 0.32.0 or newer first (0.35.0 or newer for the key roles on NG hubs).
2. HACS > Integrations > menu > *Custom repositories*: add `https://github.com/pcipci/harmony-deck-extras`,
   category *Integration*, then install **Harmony Deck Extras**.
3. Restart Home Assistant.
4. Settings > Devices & services > *Add integration* > **Harmony Deck Extras**; enter the token if your hub runs
   Harmony NG (optional).

To stop using it, remove the integration; Harmony Deck keeps working with its public data.

## License

MIT
