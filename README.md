# Dahua VTO for Home Assistant

Local push integration for Dahua VTO door stations. It speaks the Dahua DHIP
protocol (TCP 5000), receives the VTO event stream in real time and is set up
from the Home Assistant UI, without YAML.

Based on [DahuaVTO by myhomeiot](https://github.com/myhomeiot/DahuaVTO)
(GPL-3.0): same protocol client, same `dahua_vto` events and services, so
automations written for it keep working.

## Features

- UI setup (Settings → Devices & services), with reauthentication and reconfiguration.
- `sensor.dahua_vto`: `OK` while connected, attributes `deviceType` and `serialNumber`.
- `event.dahua_vto_doorbell`: fires `ring` when the call button is pressed
  (`BackKeyLight` with `State` 1 or 2; repeats within 5 s are ignored).
- `button.dahua_vto_open_door`: opens door 1. **Disabled by default**, enable it
  if your VTO drives a lock.
- Every VTO event is fired on the bus as `dahua_vto`.
- Services `dahua_vto.open_door`, `dahua_vto.send_command`, `dahua_vto.send_instance_command`.
- Automatic reconnection, diagnostics download (credentials redacted).

## Installation

1. HACS → ⋮ → *Custom repositories* → add `https://github.com/Gluxur/ha-dahua-vto`, category *Integration*.
2. Install **Dahua VTO**, restart Home Assistant.
3. Settings → Devices & services → *Add integration* → **Dahua VTO**, enter
   host, port (5000), username and password.

Requires Home Assistant 2025.12 or newer.

## Options

- **Subscribe to configuration changes** (default on): also forwards
  `client.notifyConfigChange` as `dahua_vto` events.
- **Reconnect delay** (default 10 s).

## Events

Each event of the VTO stream is fired as `event_type: dahua_vto` with the VTO
payload plus `entity_id`, for example:

```yaml
event_type: dahua_vto
data:
  Code: BackKeyLight
  Action: Pulse
  Data:
    State: 1
  entity_id: sensor.dahua_vto
```

Doorbell automation, either with the event entity:

```yaml
triggers:
  - trigger: state
    entity_id: event.dahua_vto_doorbell
```

or with the raw event (as with the original integration):

```yaml
triggers:
  - trigger: event
    event_type: dahua_vto
    event_data:
      Code: BackKeyLight
conditions:
  - condition: template
    value_template: "{{ (trigger.event.data.get('Data') or {}).get('State') | int(-1) in [1, 2] }}"
```

## Services

| Service | Fields |
| --- | --- |
| `dahua_vto.open_door` | `channel` (from 1), `short_number` (default `HA`), `timeout` |
| `dahua_vto.send_command` | `method`, `params`, `event` (default true), `tag`, `timeout` |
| `dahua_vto.send_instance_command` | `method`, `instance_params`, `params`, `event`, `tag`, `timeout` |

The reply of `send_command` / `send_instance_command` is fired as a `dahua_vto`
event with `method` (and `tag` if given). Services target `sensor.dahua_vto`.

```yaml
action: dahua_vto.send_command
target:
  entity_id: sensor.dahua_vto
data:
  method: configManager.getConfig
  params:
    name: CommGlobal
  tag: comm_global
```

## Migrating from myhomeiot/DahuaVTO

1. Remove the `sensor: - platform: dahua_vto` block from `configuration.yaml`.
2. Install this integration over the old `custom_components/dahua_vto` folder
   (same domain), restart.
3. If your YAML had a `unique_id:`, the old sensor is still in the entity
   registry and holds `sensor.dahua_vto`: delete it under Settings → Entities
   (it shows as *not provided*) before the next step.
4. Add the integration from the UI. The sensor gets the id `sensor.dahua_vto`,
   so existing automations and service calls keep working.

If your YAML used a custom `name:`, your automations reference
`sensor.<that name>`: rename the new entity to that id, or update them.
If the YAML block is left in place, an error in the log tells you to remove it.

## Limitations

No audio, video, SIP calls or hang-up. Use go2rtc or a camera integration for the video stream.

## Development

Tests need Linux (or WSL):

```bash
./run-tests.sh            # uv + pytest-homeassistant-custom-component
```

## License

GPL-3.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE).
