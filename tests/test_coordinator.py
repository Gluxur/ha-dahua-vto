"""Tests for the connection coordinator."""

import asyncio
from unittest.mock import patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
)

from custom_components.dahua_vto.const import (
    CONF_CONFIG_MANAGER_ATTACH,
    CONF_RECONNECT_DELAY,
    DOMAIN,
    SIGNAL_CONNECTION,
)
from custom_components.dahua_vto.coordinator import DahuaVTOCoordinator


def make_entry(hass: HomeAssistant, vto, password: str | None = None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Dahua VTO",
        unique_id="FAKE123",
        data={
            CONF_HOST: "127.0.0.1",
            CONF_PORT: vto.port,
            CONF_USERNAME: "admin",
            CONF_PASSWORD: password or vto.password,
        },
        options={CONF_CONFIG_MANAGER_ATTACH: True, CONF_RECONNECT_DELAY: 1},
    )
    entry.add_to_hass(hass)
    return entry


async def wait_for(predicate, timeout=3.0):
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.02)


async def test_start_success_and_bus_event(hass: HomeAssistant, fake_vto):
    coordinator = DahuaVTOCoordinator(hass, make_entry(hass, fake_vto))
    await coordinator.async_start()
    try:
        assert coordinator.connected
        assert coordinator.system_info["serialNumber"] == "FAKE123"
        events = async_capture_events(hass, DOMAIN)
        fake_vto.push_event({"Code": "BackKeyLight", "Data": {"State": 2}})
        await wait_for(lambda: len(events) == 1)
        assert events[0].data == {
            "Code": "BackKeyLight",
            "Data": {"State": 2},
            "entity_id": "sensor.dahua_vto",
        }
    finally:
        await coordinator.async_stop()


async def test_config_change_bus_event(hass: HomeAssistant, fake_vto):
    coordinator = DahuaVTOCoordinator(hass, make_entry(hass, fake_vto))
    await coordinator.async_start()
    try:
        events = async_capture_events(hass, DOMAIN)
        fake_vto.push_config_change({"A": 1})
        await wait_for(lambda: len(events) == 1)
        assert events[0].data == {
            "A": 1,
            "Code": "client.notifyConfigChange",
            "entity_id": "sensor.dahua_vto",
        }
    finally:
        await coordinator.async_stop()


async def test_start_offline_raises_not_ready(hass: HomeAssistant, fake_vto):
    entry = make_entry(hass, fake_vto)
    await fake_vto.stop()
    coordinator = DahuaVTOCoordinator(hass, entry)
    with pytest.raises(ConfigEntryNotReady):
        await coordinator.async_start()


async def test_start_bad_password_raises_auth_failed(hass: HomeAssistant, fake_vto):
    coordinator = DahuaVTOCoordinator(hass, make_entry(hass, fake_vto, "wrong"))
    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator.async_start()


async def test_reconnects_after_drop(hass: HomeAssistant, fake_vto):
    entry = make_entry(hass, fake_vto)
    coordinator = DahuaVTOCoordinator(hass, entry)
    states: list[bool] = []
    async_dispatcher_connect(
        hass, SIGNAL_CONNECTION.format(entry.entry_id), states.append
    )
    await coordinator.async_start()
    try:
        fake_vto.drop_connections()
        await wait_for(lambda: states[-1:] == [False])
        assert not coordinator.connected
        await wait_for(lambda: states[-1:] == [True])
        assert coordinator.connected
        assert fake_vto.methods.count("eventManager.attach") == 2
        assert fake_vto.connections == 2
    finally:
        await coordinator.async_stop()


async def test_reconnect_retries_while_offline(hass: HomeAssistant, fake_vto):
    entry = make_entry(hass, fake_vto)
    coordinator = DahuaVTOCoordinator(hass, entry)
    await coordinator.async_start()
    try:
        port = fake_vto.port
        await fake_vto.stop()
        await wait_for(lambda: not coordinator.connected)
        await asyncio.sleep(1.5)  # at least one failed attempt
        from .fake_vto import FakeVTO

        replacement = FakeVTO()
        replacement._server = await asyncio.start_server(
            replacement._handle, "127.0.0.1", port
        )
        replacement.port = port
        try:
            await wait_for(lambda: coordinator.connected, timeout=4)
        finally:
            await coordinator.async_stop()
            await replacement.stop()
    finally:
        await coordinator.async_stop()


async def test_auth_failure_starts_reauth(hass: HomeAssistant, fake_vto):
    entry = make_entry(hass, fake_vto)
    coordinator = DahuaVTOCoordinator(hass, entry)
    await coordinator.async_start()
    try:
        with patch.object(entry, "async_start_reauth") as start_reauth:
            fake_vto.password = "changed"
            fake_vto.drop_connections()
            await wait_for(lambda: start_reauth.called)
            connections = fake_vto.connections
            await asyncio.sleep(2.5)
            assert fake_vto.connections == connections
            assert start_reauth.call_count == 1
    finally:
        await coordinator.async_stop()


async def test_stop_closes_connection(hass: HomeAssistant, fake_vto):
    coordinator = DahuaVTOCoordinator(hass, make_entry(hass, fake_vto))
    await coordinator.async_start()
    await coordinator.async_stop()
    assert not coordinator.connected
    await asyncio.sleep(1.5)
    assert fake_vto.connections == 1


async def test_reconnect_survives_unexpected_error(hass: HomeAssistant, fake_vto):
    entry = make_entry(hass, fake_vto)
    coordinator = DahuaVTOCoordinator(hass, entry)
    await coordinator.async_start()
    try:
        real_connect = coordinator._async_connect
        calls = []

        async def flaky():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("unexpected")
            await real_connect()

        coordinator._async_connect = flaky
        fake_vto.drop_connections()
        await wait_for(lambda: len(calls) >= 2 and coordinator.connected, timeout=5)
    finally:
        await coordinator.async_stop()
