"""Tests for the dahua_vto services."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.dahua_vto.const import DOMAIN

from .conftest import wait_for

ENTITY = "sensor.dahua_vto"


async def test_send_command_fires_event(hass: HomeAssistant, fake_vto, loaded_entry):
    events = async_capture_events(hass, DOMAIN)
    await hass.services.async_call(
        DOMAIN,
        "send_command",
        {"entity_id": ENTITY, "method": "magicBox.getSystemInfo", "tag": "t1"},
        blocking=True,
    )
    assert len(events) == 1
    data = events[0].data
    assert data["method"] == "magicBox.getSystemInfo"
    assert data["tag"] == "t1"
    assert data["entity_id"] == ENTITY
    assert data["params"]["serialNumber"] == "FAKE123"
    assert "id" not in data
    assert "session" not in data


async def test_send_command_with_params_no_event(
    hass: HomeAssistant, fake_vto, loaded_entry
):
    events = async_capture_events(hass, DOMAIN)
    await hass.services.async_call(
        DOMAIN,
        "send_command",
        {
            "entity_id": ENTITY,
            "method": "configManager.getConfig",
            "params": {"name": "CommGlobal"},
            "event": False,
        },
        blocking=True,
    )
    assert events == []
    sent = [m for m in fake_vto.received if m["method"] == "configManager.getConfig"]
    assert sent[0]["params"] == {"name": "CommGlobal"}


async def test_send_instance_command(hass: HomeAssistant, fake_vto, loaded_entry):
    events = async_capture_events(hass, DOMAIN)
    await hass.services.async_call(
        DOMAIN,
        "send_instance_command",
        {
            "entity_id": ENTITY,
            "method": "accessControl.openDoor",
            "instance_params": {"channel": 0},
            "params": {"DoorIndex": 0},
        },
        blocking=True,
    )
    assert events[0].data["method"] == "accessControl.openDoor"
    await wait_for(lambda: "accessControl.destroy" in fake_vto.methods)


async def test_open_door_service(hass: HomeAssistant, fake_vto, loaded_entry):
    events = async_capture_events(hass, DOMAIN)
    await hass.services.async_call(
        DOMAIN, "open_door", {"entity_id": ENTITY, "channel": 1}, blocking=True
    )
    by_method = {m["method"]: m for m in fake_vto.received}
    assert by_method["accessControl.factory.instance"]["params"] == {"channel": 0}
    assert by_method["accessControl.openDoor"]["params"] == {
        "DoorIndex": 0,
        "ShortNumber": "HA",
    }
    assert events == []


async def test_service_not_connected(hass: HomeAssistant, fake_vto, loaded_entry):
    fake_vto.drop_connections()
    await wait_for(lambda: not loaded_entry.runtime_data.connected)
    sent = len(fake_vto.received)
    # HA skips entity services on unavailable entities: nothing is sent.
    await hass.services.async_call(
        DOMAIN,
        "send_command",
        {"entity_id": ENTITY, "method": "magicBox.getSystemInfo"},
        blocking=True,
    )
    assert len(fake_vto.received) == sent
    # Direct calls (button, races) get a clear error.
    with pytest.raises(HomeAssistantError, match="not connected"):
        await loaded_entry.runtime_data.async_open_door(1)


async def test_service_timeout(hass: HomeAssistant, fake_vto, loaded_entry):
    fake_vto.handlers["test.never"] = lambda m: None
    with pytest.raises(HomeAssistantError, match="timeout"):
        await hass.services.async_call(
            DOMAIN,
            "send_command",
            {"entity_id": ENTITY, "method": "test.never", "timeout": 1},
            blocking=True,
        )
