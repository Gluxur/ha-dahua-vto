# ha-dahua-vto: Dahua VTO integration with UI config flow — Design

Date: 2026-12-17
Status: approved 2026-12-17

## Intent

`myhomeiot/DahuaVTO` (GPL-3.0, last release 1.0.9 in Nov 2024, unmaintained since) works well
and is trusted: its DHIP protocol client (TCP 5000) is reliable on our VTO. But it is
YAML-only (`sensor: - platform: dahua_vto`), uses legacy entity patterns, and needs
`scan_interval` polling just to show "OK".

Goal: a new, maintained integration, `Gluxur/ha-dahua-vto`, that keeps the proven protocol and
the existing event/service contract, but is set up from the HA UI and follows current HA
integration standards. Plus two small conveniences: a doorbell entity and an "open door"
button. Heavier alternatives (`rroller/dahua`) were rejected as too complex for this use.

## Goals

- Config flow: add via Settings → Devices & services. Fields: host, port (default 5000),
  username, password. Login is tested before the entry is created. No YAML.
- Reauth flow (wrong password) and reconfigure flow (IP change).
- Options flow: `config_manager_attach` (default on), reconnect delay (default 10 s).
- Device registry entry: model (`deviceType`), serial number, manufacturer Dahua.
  Config entry unique_id = serial number (prevents duplicates).
- Push-based state, no polling. Entities go unavailable when the connection drops.
- **Backward compatibility (hard requirement):**
  - domain stays `dahua_vto`;
  - bus events stay `event_type: dahua_vto` with the same payload (event dict from
    `client.notifyEventStream` + `entity_id`; config changes with `Code: client.notifyConfigChange`;
    service results as today);
  - services `dahua_vto.open_door`, `send_command`, `send_instance_command` keep the same
    names and fields;
  - main entity id stays `sensor.dahua_vto` (state `OK`, attributes `deviceType`, `serialNumber`).
  The existing "When Doorbell Rings" automation (trigger on `Code: BackKeyLight`, `State` 1/2)
  must keep working untouched.
- New entities:
  - `event.dahua_vto_doorbell` (event entity, event type `ring`): fires when
    `BackKeyLight` arrives with `Data.State` in {1, 2}, the rule proven on our VTO.
    Debounce: ignore repeats within 5 s.
  - `button.dahua_vto_open_door`: calls `accessControl.openDoor` on channel 1, same as
    `open_door` service with defaults. **Disabled by default** in the entity registry: our VTO
    drives no lock today, so it cannot be tested on our hardware; other users of the public
    repo can enable it. Tests cover it with the fake DHIP server only.
- Installable through HACS as a custom repository; versioned releases (start at 2.0.0).
- Diagnostics download with password redacted.

## Non-goals

- Two-way audio, video, SIP, answering calls, hang-up (upstream issues #45/#49/#52).
- Camera entity (video stays with go2rtc, see existing setup).
- Support for multiple door channels in the button (services still accept any channel).
- Importing the old YAML config automatically (single install, manual migration is simpler).
- Publishing to HACS default store (maybe later).

## Anti-goals

- Changing the DHIP protocol behaviour that works today (login sequence, keepalive, attach).
- Breaking the `dahua_vto` event payload or service fields.
- Any personal data in the repo or its history: no real name, no local IPs, no home domains,
  no email other than the GitHub noreply address.

## Constraints

- License: GPL-3.0 (derivative work). README and a NOTICE credit myhomeiot/DahuaVTO.
- Commits: author `Gluxur <5436326+Gluxur@users.noreply.github.com>`, repo-local git config,
  no Claude co-author trailer. GitHub writes via `GH_TOKEN=$(gh auth token --user Gluxur)`.
- Minimum HA version: 2025.12 (declared in `hacs.json`).
- No external Python requirements (pure asyncio, as today).

## Approaches considered

- **A. Fork `myhomeiot/DahuaVTO`**: keeps history and credit, PR-able upstream; stays
  visually attached to the original.
- **B. New repo `Gluxur/ha-dahua-vto` (chosen)**: own identity, README, issues; credit and
  license kept manually. Chosen by the user.
- **C. Local-only in `custom_components`**: no HACS, no versioning. Rejected.
- (`rroller/dahua` migration: rejected, too complex for what is used.)

## Design

```
custom_components/dahua_vto/
  __init__.py      setup/unload entry, runtime_data, service registration (async_setup)
  const.py         DOMAIN, defaults, conf keys, DHIP constants
  client.py        DHIP protocol client — pure asyncio, no HA imports (unit-testable)
  coordinator.py   connection manager: reconnect loop, availability, dispatches events
  config_flow.py   user / reauth / reconfigure steps + options flow
  entity.py        base entity (device_info, availability)
  sensor.py        sensor.dahua_vto (compat "OK" sensor)
  event.py         doorbell event entity
  button.py        open door button
  diagnostics.py
  services.yaml, strings.json, translations/en.json, translations/fr.json, manifest.json
hacs.json, README.md, NOTICE, LICENSE
tests/  (pytest-homeassistant-custom-component)
.github/workflows/  hassfest, HACS validation, pytest
```

- `client.py`: port of `DahuaVTOClient` with upstream bugs fixed:
  - `DAHUA_LOGIN_PARAMS` global dict is mutated on login (copy it);
  - `data_received` may call `set_exception` on an already-done future;
  - single pending-response slot: concurrent commands overwrite each other →
    map of request id → future.
  Exposes `connect()`, `async_command()`, an event callback, and a "connection lost" signal.
- `coordinator.py`: owns the client, runs the reconnect loop (delay from options), calls
  `getSystemInfo` after login, fires `dahua_vto` bus events exactly as today, notifies
  entities of connect/disconnect via dispatcher. First connect failure at setup →
  `ConfigEntryNotReady`; auth error → `ConfigEntryAuthFailed` (triggers reauth).
- Config flow test connection: connect, login, `magicBox.getSystemInfo`, disconnect; errors
  `cannot_connect`, `invalid_auth`, `already_configured`.
- Entity naming: device name "Dahua VTO"; sensor uses `has_entity_name` with name `None`
  so it resolves to `sensor.dahua_vto`.
- Translations EN + FR.

## Migration on our HA (after release, with explicit go)

1. Add custom repo in HACS, install over the old `custom_components/dahua_vto`.
2. Remove `sensor: - platform: dahua_vto` from `configuration.yaml`, restart.
3. Add integration from the UI (host, admin, password).
4. Check `sensor.dahua_vto` = OK, ring the doorbell: automation fires, `event.dahua_vto_doorbell` updates.
5. Update `doc/configuration-summary.md`.
Dry-run diff shown before any change to the HA config.

## Calls made by Claude (check these)

- Repo name `ha-dahua-vto`, public, version 2.0.0, min HA 2025.12.
- Keep the "OK" sensor for compatibility rather than replacing it with a connectivity binary sensor.
- Doorbell rule = `BackKeyLight` State 1/2 with 5 s debounce (not `Invite`, unverified on our model).
- Button targets door channel 1 only, and is disabled by default (user: our VTO controls no lock yet).
- No YAML import; manual migration.
- Fix the three upstream client bugs listed above.

## Left to the builder

- Exact test layout and fake DHIP server for client tests.
- Internal naming, logging levels, CI details.
