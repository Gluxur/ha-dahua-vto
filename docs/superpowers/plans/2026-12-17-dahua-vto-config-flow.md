# ha-dahua-vto Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** New HACS integration `Gluxur/ha-dahua-vto` (domain `dahua_vto`) that ports myhomeiot/DahuaVTO's DHIP client to a UI config flow, keeps the event/service contract, and adds a doorbell event entity and an open-door button.

**Architecture:** `client.py` is a pure-asyncio DHIP client (no HA imports). `coordinator.py` owns one client per config entry, runs the reconnect loop, fires `dahua_vto` bus events exactly like upstream and broadcasts state over dispatcher signals. Entities (`sensor`, `event`, `button`) subscribe to those signals; services are platform entity services on the sensor.

**Tech Stack:** Python 3.13, Home Assistant ≥ 2025.12, pytest + `pytest-homeassistant-custom-component` (phcc), uv, GitHub Actions (hassfest, HACS action, pytest).

**Spec:** `docs/superpowers/specs/2026-12-17-dahua-vto-config-flow-design.md`
**Upstream reference:** `https://github.com/myhomeiot/DahuaVTO/blob/master/custom_components/dahua_vto/sensor.py` (v1.0.9). Read it before Task 2.

## Global Constraints

- Domain `dahua_vto`; bus `event_type: dahua_vto`; services `open_door`, `send_command`, `send_instance_command` with upstream field names and defaults; main entity id `sensor.dahua_vto`, state `OK`, attributes `deviceType`, `serialNumber`.
- Version `2.0.0`; `hacs.json` `"homeassistant": "2025.12.0"`; manifest `iot_class: local_push`, `config_flow: true`, `requirements: []`, `codeowners: ["@Gluxur"]`.
- Defaults: port `5000`, reconnect delay `10` s (options range 1–300), `config_manager_attach` `true`, service timeout `5` s, keepalive fallback `60` s, doorbell debounce `5` s, button door channel `1`.
- License GPL-3.0 (copy upstream LICENSE verbatim); README + NOTICE credit myhomeiot/DahuaVTO.
- No personal data anywhere in the repo or history: no real name, no `192.168.*` addresses (use `192.0.2.10` in docs/tests), no home domains, no email except `5436326+Gluxur@users.noreply.github.com`.
- Commits: repo-local `user.name Gluxur`, `user.email 5436326+Gluxur@users.noreply.github.com`; **no** `Co-Authored-By: Claude` trailer (user rule for Gluxur public repos).
- GitHub writes only with `GH_TOKEN=$(gh auth token --user Gluxur)`; never `gh auth switch`.
- Tests run in WSL (HA does not run on native Windows):
  `wsl -d Ubuntu -- bash -lc "cd /mnt/d/HomeAssistant/ha-dahua-vto && uv run pytest -q <args>"` — written below as `PYTEST <args>`.

## Review Focus

1. **VTO reboots / Wi-Fi drop mid-session** → entities go unavailable, one reconnect after the delay, no second heartbeat task, no leaked tasks on unload. Test: Task 3 `test_reconnects_after_drop`, Task 5 `test_unload_cancels_tasks`.
2. **TCP framing**: one packet split over several reads, several packets in one read → all messages decoded in order. Test: Task 2 `test_split_and_coalesced_packets`.
3. **Password changed on the VTO while running** → reauth flow started once, reconnect loop stops (no log spam). Test: Task 3 `test_auth_failure_starts_reauth`.
4. **VTO offline at HA startup** → `ConfigEntryNotReady`, HA retries. Test: Task 5 `test_setup_retry_when_offline`.
5. **Odd event payloads** (`BackKeyLight` with no `Data`, `State` as string `"1"`, `State` = 0/3, non-dict `Data`) → no exception, ring only for 1/2. Test: Task 6 `test_is_ring_cases`.

---

### Task 1: Repo scaffold, tooling, CI

**Files:**
- Create: `custom_components/dahua_vto/manifest.json`, `custom_components/dahua_vto/const.py`, `hacs.json`, `pyproject.toml`, `tests/__init__.py`, `tests/conftest.py`, `tests/test_manifest.py`, `.github/workflows/validate.yml`, `.gitignore`, `LICENSE`, `NOTICE`, `README.md` (stub, title + credit)

**Interfaces:**
- Produces (`const.py`): `DOMAIN = "dahua_vto"`, `DEFAULT_NAME = "Dahua VTO"`, `DEFAULT_PORT = 5000`, `DEFAULT_RECONNECT_DELAY = 10`, `DEFAULT_KEEPALIVE = 60`, `SERVICE_DEFAULT_TIMEOUT = 5`, `RING_DEBOUNCE = 5`, `CONF_CONFIG_MANAGER_ATTACH = "config_manager_attach"`, `CONF_RECONNECT_DELAY = "reconnect_delay"`, `SIGNAL_CONNECTION = "dahua_vto_connection_{}"`, `SIGNAL_EVENT = "dahua_vto_event_{}"` (format with entry_id).
- `tests/conftest.py`: autouse fixture `auto_enable_custom_integrations(enable_custom_integrations)`.

- [ ] **Step 1:** `git init` in `D:\HomeAssistant\ha-dahua-vto` (spec already there), set repo-local identity (Global Constraints), verify `git config user.email`.
- [ ] **Step 2:** In WSL: ensure `uv` exists (`curl -LsSf https://astral.sh/uv/install.sh | sh` if missing). `pyproject.toml`: `requires-python = ">=3.13"`, dev deps `pytest-homeassistant-custom-component` (latest release), `[tool.pytest.ini_options] asyncio_mode = "auto"`, `testpaths = ["tests"]`. Run `uv sync`. Use a WSL-side venv (`UV_PROJECT_ENVIRONMENT=$HOME/.venvs/ha-dahua-vto`) if `/mnt/d` venv is too slow; record the choice in README dev section.
- [ ] **Step 3: Write failing test** `tests/test_manifest.py::test_manifest`: load manifest JSON, assert `domain == "dahua_vto"`, `config_flow is True`, `version == "2.0.0"`, `iot_class == "local_push"`, `requirements == []`; load `hacs.json`, assert `homeassistant == "2025.12.0"`.
- [ ] **Step 4:** `PYTEST tests/test_manifest.py` → FAIL (file missing).
- [ ] **Step 5:** Create manifest (also `documentation`/`issue_tracker` → `https://github.com/Gluxur/ha-dahua-vto`, `dependencies: []`), `hacs.json` (`name: "Dahua VTO"`), `const.py`, LICENSE, NOTICE, README stub, `.gitignore` (Python + `.venv`).
- [ ] **Step 6:** CI `validate.yml` on push/PR: job `hassfest` (`home-assistant/actions/hassfest@master`), job `hacs` (`hacs/action@main`, `category: integration`), job `tests` (ubuntu, Python 3.13, `uv sync`, `uv run pytest`).
- [ ] **Step 7:** `PYTEST` → PASS.
- [ ] **Step 8: Commit** `chore: scaffold ha-dahua-vto integration` (includes spec + this plan).

### Task 2: DHIP client + fake VTO

**Files:**
- Create: `custom_components/dahua_vto/client.py`, `tests/fake_vto.py`, `tests/test_client.py`

**Interfaces:**
- Produces (`client.py`):
  - `class DahuaVTOError(Exception)`, `class DahuaAuthError(DahuaVTOError)`, `class DahuaConnectionError(DahuaVTOError)`.
  - `class DahuaVTOClient(host: str, port: int, username: str, password: str, *, on_event: Callable[[dict], None], config_manager_attach: bool = True, connect_timeout: float = 10)`
    - `async def async_connect(self) -> dict` — TCP connect, two-step `global.login`, start keepalive, `eventManager.attach {"codes": ["All"]}`, optional `configManager.attach {"name": "CommGlobal"}`, `magicBox.getSystemInfo`; returns and stores `system_info = {"deviceType": ..., "serialNumber": ...}`. Raises `DahuaAuthError` if the hashed login is rejected, `DahuaConnectionError` on socket error/timeout.
    - `async def async_command(self, message: dict, timeout: float = 5) -> dict` — returns full response (`id`, `session` included); raises `asyncio.TimeoutError`, `DahuaConnectionError` if not connected.
    - `async def async_instance_command(self, method: str, instance_params: Any, params: Any, timeout: float = 5) -> dict | None` — `<service>.factory.instance` → call with `object` → always `<service>.destroy`; `None` if factory returns falsy result.
    - `async def async_wait_closed(self) -> None` — resolves when the connection ends for any reason.
    - `async def async_close(self) -> None` — idempotent; cancels keepalive, fails pending futures with `DahuaConnectionError`.
    - attributes `connected: bool`, `system_info: dict | None`.
  - `on_event` receives, unchanged from upstream semantics: each dict of `params.eventList` for `client.notifyEventStream`; for `client.notifyConfigChange` the `params.table` dict with `Code = "client.notifyConfigChange"` added. `on_event` exceptions are logged, never kill the connection.
- Produces (`tests/fake_vto.py`): `class FakeVTO(username="admin", password="secret", serial="FAKE123", device_type="VTO2000A")` with `async start() -> int` (port on 127.0.0.1), `async stop()`, `received: list[dict]`, `push_event(event: dict)`, `push_config_change(table: dict)`, `drop_connections()`, `keep_alive_interval: int | None`, `handlers: dict[str, Callable[[dict], dict]]` to override replies per method; default replies for login, attach, getSystemInfo, keepAlive, `accessControl.factory.instance` (result 42), `accessControl.openDoor`, `accessControl.destroy`. A `fake_vto` pytest fixture (in `tests/conftest.py`) starts/stops it. phcc allows `127.0.0.1` sockets; if blocked, use `socket_enabled` fixture in `fake_vto`.

Protocol facts to keep from upstream: header `struct "<QLLQQ"` = (`0x5049484400000020`, session, request_id, len, len); first login params `{"clientType": "", "ipAddr": "(null)", "loginType": "Direct"}` (**copy** the dict — upstream mutates the module constant); challenge error code `268632079` carries `session`, `params.random`, `params.realm`; password = `MD5(user:random:MD5(user:realm:password).upper()).upper()`; keepalive every `keepAliveInterval` from login reply (fallback 60) with `global.keepAlive {"timeout": n, "action": true}`; responses matched by `id` through a `dict[int, Future]` (upstream single slot is a bug).

- [ ] **Step 1: Write failing tests** in `tests/test_client.py`:
  - `test_login_and_system_info`: `async_connect()` returns `{"deviceType": "VTO2000A", "serialNumber": "FAKE123"}`; fake `received` methods in order start with `global.login`, `global.login`, then include `eventManager.attach`, `configManager.attach`, `magicBox.getSystemInfo`; second login `params.password` equals the hash formula above.
  - `test_login_params_not_mutated`: after connect, `client.DAHUA_LOGIN_PARAMS` has no `userName`/`password` keys.
  - `test_wrong_password_raises_auth_error`: fake password `"other"` → `pytest.raises(DahuaAuthError)`.
  - `test_connection_refused_raises_connection_error`: unused port → `DahuaConnectionError`.
  - `test_config_manager_attach_disabled`: flag False → no `configManager.attach` received.
  - `test_events_forwarded`: `push_event({"Code": "BackKeyLight", "Data": {"State": 1}})` → `on_event` called with that dict; `push_config_change({"X": 1})` → `{"X": 1, "Code": "client.notifyConfigChange"}`.
  - `test_concurrent_commands`: two `async_command` via `asyncio.gather` with fake replying in reverse order → each gets its own reply.
  - `test_split_and_coalesced_packets`: fake sends one packet in 3 writes, then 2 packets in one write → 3 events received in order.
  - `test_instance_command_destroys`: `async_instance_command("accessControl.openDoor", {"channel": 0}, {"DoorIndex": 0, "ShortNumber": "HA"})` → received `accessControl.factory.instance`, `accessControl.openDoor` with `object: 42`, `accessControl.destroy` with `object: 42`.
  - `test_keepalive_sent`: `keep_alive_interval = 1` → `global.keepAlive` received within 2.5 s.
  - `test_wait_closed_on_drop`: `drop_connections()` → `async_wait_closed()` resolves within 1 s, `connected is False`, pending `async_command` raises `DahuaConnectionError`.
  - `test_wrong_proto_closes`: fake sends a header with bad magic → `async_wait_closed()` resolves.
  - `test_on_event_exception_does_not_disconnect`: callback raising → still `connected`.
- [ ] **Step 2:** `PYTEST tests/test_client.py` → FAIL (import error).
- [ ] **Step 3:** Implement `FakeVTO`, then `DahuaVTOClient` per the interface above (asyncio `Protocol` or streams, implementer's choice).
- [ ] **Step 4:** `PYTEST tests/test_client.py` → PASS.
- [ ] **Step 5: Commit** `feat: add DHIP client with fake VTO test server`.

### Task 3: Coordinator (connection manager, bus events)

**Files:**
- Create: `custom_components/dahua_vto/coordinator.py`, `tests/test_coordinator.py`

**Interfaces:**
- Consumes: Task 2 client; Task 1 constants.
- Produces: `class DahuaVTOCoordinator(hass: HomeAssistant, entry: ConfigEntry)`:
  - `async def async_start(self) -> None` — first connect; `DahuaAuthError` → raise `ConfigEntryAuthFailed`; `DahuaConnectionError`/timeout → raise `ConfigEntryNotReady`; on success starts the background reconnect loop with `entry.async_create_background_task`.
  - `async def async_stop(self) -> None` — cancels loop, closes client.
  - `connected: bool`, `system_info: dict`, `client: DahuaVTOClient | None`.
  - `def fire_bus_event(self, data: dict) -> None` — adds `entity_id` = the registry entity id of the sensor (`er.async_get(hass).async_get_entity_id("sensor", DOMAIN, entry.unique_id)`, fallback `"sensor.dahua_vto"`) and fires `dahua_vto`.
  - On every client event: `fire_bus_event(event)` then `async_dispatcher_send(hass, SIGNAL_EVENT.format(entry.entry_id), event)`.
  - On connect / disconnect: `async_dispatcher_send(hass, SIGNAL_CONNECTION.format(entry.entry_id), connected: bool)`.
  - Reconnect loop: wait closed → signal False → sleep `options[CONF_RECONNECT_DELAY]` → connect → signal True; on `DahuaAuthError` call `entry.async_start_reauth(hass)` and exit the loop; other errors log once per outage at warning, then debug.
  - Client built with `on_event` scheduling via `hass.loop.call_soon_threadsafe` not needed (same loop): call directly.
- Tests use `MockConfigEntry(domain=DOMAIN, unique_id="FAKE123", data={host: "127.0.0.1", port, username, password}, options={...})` with `fake_vto`, and `freezer`/`async_fire_time_changed` or a reconnect delay of 1 s.

- [ ] **Step 1: Write failing tests**:
  - `test_start_success_and_bus_event`: start; `async_capture_events(hass, "dahua_vto")`; `push_event({"Code": "BackKeyLight", "Data": {"State": 2}})` → one bus event with `Code == "BackKeyLight"` and `entity_id == "sensor.dahua_vto"`.
  - `test_config_change_bus_event`: `push_config_change({"A": 1})` → bus event data `{"A": 1, "Code": "client.notifyConfigChange", "entity_id": "sensor.dahua_vto"}`.
  - `test_start_offline_raises_not_ready`, `test_start_bad_password_raises_auth_failed`.
  - `test_reconnects_after_drop`: record SIGNAL_CONNECTION values; `drop_connections()` → `[True, False]`… after delay → `[..., True]`; fake saw exactly 2 `eventManager.attach`; exactly one keepalive task alive.
  - `test_auth_failure_starts_reauth`: running; fake password changed; drop → after delay a reauth flow exists (`hass.config_entries.flow.async_progress()` has `source == "reauth"`), loop finished, no further connect attempts after 2 more delays.
- [ ] **Step 2:** `PYTEST tests/test_coordinator.py` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** PASS.
- [ ] **Step 5: Commit** `feat: add connection coordinator firing dahua_vto events`.

### Task 4: Config flow, options, translations

**Files:**
- Create: `custom_components/dahua_vto/config_flow.py`, `strings.json`, `translations/en.json`, `translations/fr.json`, `tests/test_config_flow.py`

**Interfaces:**
- Consumes: Task 2 client.
- Produces: `async def async_validate_input(hass, data: dict) -> dict` (connect, return `system_info`, close; raises `DahuaAuthError`/`DahuaConnectionError`); `class DahuaVTOConfigFlow(ConfigFlow, domain=DOMAIN)`, `VERSION = 1`, steps `user`, `reauth`→`reauth_confirm`, `reconfigure`; `class DahuaVTOOptionsFlow(OptionsFlowWithReload)`.
- Entry: title `"Dahua VTO"`, `unique_id` = `serialNumber`, `data` = host/port/username/password, default options `{config_manager_attach: True, reconnect_delay: 10}`.
- Errors keys: `cannot_connect`, `invalid_auth`, `unknown`; aborts: `already_configured` (updates host/port), `reauth_successful`, `reconfigure_successful`, `wrong_device` (reconfigure/reauth reaching another serial).
- FR strings: titles "Platine Dahua VTO", fields "Hôte", "Port", "Utilisateur", "Mot de passe", "S'abonner aux changements de configuration", "Délai de reconnexion (s)". Entity names in `strings.json` `entity` section: sensor (none), event `doorbell` "Doorbell"/"Sonnette", button `open_door` "Open door"/"Ouvrir la porte".

- [ ] **Step 1: Write failing tests** (all against `fake_vto`):
  - `test_user_flow_creates_entry`: result `CREATE_ENTRY`, title `"Dahua VTO"`, `unique_id == "FAKE123"`, options defaults as above.
  - `test_user_flow_invalid_auth`, `test_user_flow_cannot_connect` → form with `errors == {"base": "invalid_auth"}` / `cannot_connect`; then a corrected submit creates the entry.
  - `test_user_flow_already_configured_updates_host`.
  - `test_reauth_flow_updates_password` → abort `reauth_successful`, entry password updated.
  - `test_reconfigure_flow_updates_host` and `test_reconfigure_wrong_device` (fake serial `"OTHER"`) → abort `wrong_device`.
  - `test_options_flow`: set `reconnect_delay = 30`, `config_manager_attach = False` → saved; out-of-range `0` rejected by schema.
- [ ] **Step 2:** FAIL. **Step 3:** Implement (`vol.Range(min=1, max=300)` for delay). **Step 4:** PASS.
- [ ] **Step 5: Commit** `feat: add config, reauth, reconfigure and options flows`.

### Task 5: Setup entry, base entity, compat sensor, services

**Files:**
- Create: `custom_components/dahua_vto/__init__.py`, `entity.py`, `sensor.py`, `services.yaml`, `tests/test_init.py`, `tests/test_sensor.py`, `tests/test_services.py`

**Interfaces:**
- Consumes: Tasks 3–4.
- Produces:
  - `type DahuaVTOConfigEntry = ConfigEntry[DahuaVTOCoordinator]`; `PLATFORMS = [Platform.SENSOR, Platform.EVENT, Platform.BUTTON]` (event/button modules arrive in Tasks 6–7; until then list only SENSOR and extend there).
  - `async_setup(hass, config)` registers the 3 services with `service.async_register_platform_entity_service(hass, DOMAIN, name, entity_domain=SENSOR_DOMAIN, schema=..., func=...)`; if `config` holds a legacy `sensor: platform: dahua_vto` block, `sensor.async_setup_platform` logs one error: "YAML configuration is no longer supported, remove it and add the integration from the UI".
  - `class DahuaVTOEntity(Entity)` in `entity.py`: `_attr_has_entity_name = True`, `_attr_should_poll = False`, `device_info` = identifiers `{(DOMAIN, serial)}`, name `"Dahua VTO"`, manufacturer `"Dahua"`, model `deviceType`, `serial_number`; `available` = `coordinator.connected`; subscribes to `SIGNAL_CONNECTION` in `async_added_to_hass`.
  - `DahuaVTOSensor(DahuaVTOEntity, SensorEntity)`: `_attr_name = None`, `unique_id = serial`, `native_value = "OK"` when connected, `extra_state_attributes = {"deviceType", "serialNumber"}`. Methods (upstream signatures, kept): `async_send_command(method, params, event, tag, timeout)`, `async_send_instance_command(method, instance_params, params, event, tag, timeout)`, `async_open_door(channel, short_number, timeout)`; errors → `HomeAssistantError("not connected")` / `HomeAssistantError("timeout")`; when `event` is true fire the result like upstream: drop `id`/`session`, set `method`, `tag` if given, then `coordinator.fire_bus_event(result)`. `async_open_door` = `async_instance_command("accessControl.openDoor", {"channel": channel - 1}, {"DoorIndex": 0, "ShortNumber": short_number})`, no event.
  - Service schemas: upstream fields/defaults (`event` default True, `tag` None, `timeout` 5, `short_number` "HA", `channel` required int).
  - `services.yaml`: port upstream file, target `entity: integration: dahua_vto, domain: sensor`, no IP in examples.

- [ ] **Step 1: Write failing tests**:
  - `test_init.py::test_setup_and_unload`: entry loads, state `LOADED`; unload → `NOT_LOADED`, fake connection closed.
  - `test_init.py::test_setup_retry_when_offline`: fake stopped → entry `SETUP_RETRY`.
  - `test_init.py::test_unload_cancels_tasks`: after unload no pending tasks named by coordinator remain (`hass.async_block_till_done()` finishes, phcc's lingering-task check passes).
  - `test_init.py::test_yaml_platform_logs_error`: `async_setup_component(hass, "sensor", {"sensor": [{"platform": "dahua_vto", "host": "x"}]})` → `caplog` contains "no longer supported".
  - `test_sensor.py::test_sensor_state_and_attrs`: `sensor.dahua_vto` state `OK`, attrs `deviceType == "VTO2000A"`, `serialNumber == "FAKE123"`; device registry entry has manufacturer `Dahua`, model `VTO2000A`; after `drop_connections()` state `unavailable`.
  - `test_services.py::test_send_command_fires_event`: call `dahua_vto.send_command` `{entity_id: sensor.dahua_vto, method: "magicBox.getSystemInfo", tag: "t1"}` blocking → bus event with `method == "magicBox.getSystemInfo"`, `tag == "t1"`, `entity_id == "sensor.dahua_vto"`, no `id`/`session`.
  - `test_services.py::test_send_instance_command`, `test_open_door_service` (fake received `accessControl.openDoor` with `params == {"DoorIndex": 0, "ShortNumber": "HA"}` and factory `channel == 0` for `channel: 1`).
  - `test_services.py::test_service_not_connected` → `HomeAssistantError`, message `"not connected"`; `test_service_timeout` (fake handler never replies, `timeout: 1`) → `"timeout"`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** `PYTEST` (full suite) → PASS.
- [ ] **Step 5: Commit** `feat: set up entry with compat sensor and services`.

### Task 6: Doorbell event entity

**Files:**
- Create: `custom_components/dahua_vto/event.py`, `tests/test_event.py`
- Modify: `__init__.py` (`PLATFORMS` += `Platform.EVENT`)

**Interfaces:**
- Produces: `def is_ring(event: Any) -> bool` — `True` iff `event` is a dict, `Code == "BackKeyLight"`, `Data` is a dict and `int(Data["State"])` ∈ {1, 2}; any conversion failure → `False`. `DahuaVTODoorbell(DahuaVTOEntity, EventEntity)`: `translation_key = "doorbell"`, `device_class = EventDeviceClass.DOORBELL`, `event_types = ["ring"]`, `unique_id = f"{serial}_doorbell"` → entity id `event.dahua_vto_doorbell`; listens to `SIGNAL_EVENT`, triggers `ring` unless the previous ring was < `RING_DEBOUNCE` s ago (`time.monotonic()`).

- [ ] **Step 1: Write failing tests**:
  - `test_is_ring_cases` (parametrized): State 1 → True; 2 → True; `"1"` → True; 0, 3 → False; no `Data` → False; `Data = "x"` → False; `State = "abc"` → False; `Code = "Invite"` → False; event `None` → False.
  - `test_doorbell_entity_triggers`: push ring → `event.dahua_vto_doorbell` state becomes a timestamp, attribute `event_type == "ring"`.
  - `test_doorbell_debounce`: two rings 1 s apart → one state change; after 6 s (patched monotonic) another ring → second change.
  - `test_bus_event_still_fired_for_ring`: legacy `dahua_vto` bus event still fired for every push (compat with existing automations).
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS.
- [ ] **Step 5: Commit** `feat: add doorbell event entity`.

### Task 7: Open-door button (disabled by default)

**Files:**
- Create: `custom_components/dahua_vto/button.py`, `tests/test_button.py`
- Modify: `__init__.py` (`PLATFORMS` += `Platform.BUTTON`)

**Interfaces:**
- Produces: `DahuaVTOOpenDoorButton(DahuaVTOEntity, ButtonEntity)`: `translation_key = "open_door"`, `unique_id = f"{serial}_open_door"`, `entity_registry_enabled_default = False`; `async_press` → same instance command as `async_open_door(channel=1, short_number="HA", timeout=5)` (share one helper with the sensor, e.g. `coordinator.async_open_door(channel, short_number, timeout)`; move the sensor's call to it).

- [ ] **Step 1: Write failing tests**: `test_button_disabled_by_default` (registry entry `disabled_by == INTEGRATION`); `test_button_press_opens_door` (enable via registry, reload, press → fake received `accessControl.openDoor` on factory channel 0).
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** full `PYTEST` PASS.
- [ ] **Step 5: Commit** `feat: add open-door button, disabled by default`.

### Task 8: Diagnostics, README, CI green, publish

**Files:**
- Create: `custom_components/dahua_vto/diagnostics.py`, `tests/test_diagnostics.py`
- Modify: `README.md`, `NOTICE`

**Interfaces:**
- Produces: `async_get_config_entry_diagnostics(hass, entry) -> dict` = `{"entry": async_redact_data(entry.as_dict(), {CONF_PASSWORD, CONF_USERNAME, CONF_HOST}), "connected": bool, "system_info": dict}`.

- [ ] **Step 1: Write failing test** `test_diagnostics_redacts`: output contains `"**REDACTED**"` for password, username and host; `system_info.serialNumber == "FAKE123"`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS.
- [ ] **Step 5:** README: what it is, credit + link to myhomeiot/DahuaVTO, install via HACS custom repository, setup via UI, entities, bus event format (example `BackKeyLight` automation identical to upstream), services, options, migration from myhomeiot (remove YAML, install over old folder, add from UI), limitations (no audio/video/calls), dev/test commands. Use `192.0.2.10` in examples.
- [ ] **Step 6:** Privacy scan: `git grep -nE "192\.168|<real-name>|<home-domain>|<personal-email>"` → no output. `git log --format='%an %ae%n%B' | grep -i claude` → no output.
- [ ] **Step 7: Commit** `feat: add diagnostics and documentation`.
- [ ] **Step 8 (needs user go — outward-facing):** check `GH_TOKEN=$(gh auth token --user Gluxur) gh api user --jq .login` prints `Gluxur`; create public repo `Gluxur/ha-dahua-vto` with description "Dahua VTO intercom for Home Assistant (DHIP, local push, UI setup)", push `main`, wait for CI (`gh run watch`) → all 3 jobs green.
- [ ] **Step 9 (needs user go):** tag `v2.0.0`, `gh release create v2.0.0` with short notes.

### Task 9: Migration on the user's Home Assistant (manual, with user)

No code. Follow the "validate before HA changes" rule: show the dry-run diff, wait for explicit go.

- [ ] **Step 1:** Show diff: removal of the `sensor: - platform: dahua_vto` block in `home-assistant-config/configuration.yaml` (keep other `sensor:` entries if any), plus `doc/configuration-summary.md` / `doc/improvements.md` lines about it.
- [ ] **Step 2 (go):** add HACS custom repo `Gluxur/ha-dahua-vto`, install 2.0.0 over `custom_components/dahua_vto`, apply diff, restart HA.
- [ ] **Step 3:** Add the integration from the UI (host, `admin`, password). Check `sensor.dahua_vto` = `OK` with real `deviceType`/`serialNumber`.
- [ ] **Step 4:** Ring the doorbell: automation "When Doorbell Rings - Snapshot & Notify" runs (trace), `event.dahua_vto_doorbell` updates once.
- [ ] **Step 5:** Commit the HA config change in its own repo.
