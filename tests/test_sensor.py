"""Tests for the compatibility sensor."""

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from custom_components.dahua_vto.const import DOMAIN

from .conftest import wait_for


async def test_sensor_state_and_attrs(hass: HomeAssistant, fake_vto, loaded_entry):
    state = hass.states.get("sensor.dahua_vto")
    assert state is not None
    assert state.state == "OK"
    assert state.attributes["deviceType"] == "VTO2000A"
    assert state.attributes["serialNumber"] == "FAKE123"

    devices = dr.async_entries_for_config_entry(
        dr.async_get(hass), loaded_entry.entry_id
    )
    assert len(devices) == 1
    device = devices[0]
    assert (DOMAIN, "FAKE123") in device.identifiers
    assert device.manufacturer == "Dahua"
    assert device.model == "VTO2000A"
    assert device.serial_number == "FAKE123"
    assert device.name == "Dahua VTO"

    fake_vto.drop_connections()
    await wait_for(
        lambda: hass.states.get("sensor.dahua_vto").state == STATE_UNAVAILABLE
    )
    await wait_for(lambda: hass.states.get("sensor.dahua_vto").state == "OK")
