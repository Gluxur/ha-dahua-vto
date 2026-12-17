"""Shared fixtures."""

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom integrations in all tests."""
    yield


@pytest.fixture
async def fake_vto(socket_enabled):
    """A running fake VTO on 127.0.0.1."""
    from .fake_vto import FakeVTO

    vto = FakeVTO()
    await vto.start()
    yield vto
    await vto.stop()


@pytest.fixture
def make_entry(hass, fake_vto):
    """Factory for a config entry pointing at the fake VTO."""
    from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.dahua_vto.const import (
        CONF_CONFIG_MANAGER_ATTACH,
        CONF_RECONNECT_DELAY,
        DOMAIN,
    )

    def _make(**options):
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="Dahua VTO",
            unique_id="FAKE123",
            data={
                CONF_HOST: "127.0.0.1",
                CONF_PORT: fake_vto.port,
                CONF_USERNAME: "admin",
                CONF_PASSWORD: fake_vto.password,
            },
            options={CONF_CONFIG_MANAGER_ATTACH: True, CONF_RECONNECT_DELAY: 1, **options},
        )
        entry.add_to_hass(hass)
        return entry

    return _make


@pytest.fixture
async def loaded_entry(hass, make_entry):
    """A config entry set up against the fake VTO."""
    entry = make_entry()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry
    if entry.state.recoverable:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def wait_for(predicate, timeout=3.0):
    """Poll until predicate() is true."""
    import asyncio

    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.02)
