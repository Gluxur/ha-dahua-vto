"""Tests for setup and unload."""

import logging

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from .conftest import wait_for


async def test_setup_and_unload(hass: HomeAssistant, fake_vto, loaded_entry):
    assert loaded_entry.state is ConfigEntryState.LOADED
    assert loaded_entry.runtime_data.connected
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    await hass.async_block_till_done()
    assert loaded_entry.state is ConfigEntryState.NOT_LOADED
    await wait_for(lambda: not fake_vto._writers)


async def test_setup_retry_when_offline(hass: HomeAssistant, fake_vto, make_entry):
    entry = make_entry()
    await fake_vto.stop()
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_auth_failed(hass: HomeAssistant, fake_vto, make_entry):
    entry = make_entry()
    fake_vto.password = "changed"
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_unload_cancels_tasks(hass: HomeAssistant, fake_vto, loaded_entry):
    fake_vto.drop_connections()
    await wait_for(lambda: not loaded_entry.runtime_data.connected)
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    await hass.async_block_till_done()
    connections = fake_vto.connections
    import asyncio

    await asyncio.sleep(1.5)
    assert fake_vto.connections == connections


async def test_yaml_platform_logs_error(hass: HomeAssistant, caplog):
    caplog.set_level(logging.ERROR)
    await async_setup_component(
        hass,
        "sensor",
        {"sensor": [{"platform": "dahua_vto", "host": "192.0.2.10"}]},
    )
    await hass.async_block_till_done()
    assert "no longer supported" in caplog.text
