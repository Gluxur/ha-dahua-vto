"""Tests for the open-door button."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .conftest import wait_for

ENTITY = "button.dahua_vto_open_door"


async def test_button_disabled_by_default(hass: HomeAssistant, loaded_entry):
    entry = er.async_get(hass).async_get(ENTITY)
    assert entry is not None
    assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert hass.states.get(ENTITY) is None


async def test_button_press_opens_door(hass: HomeAssistant, fake_vto, loaded_entry):
    er.async_get(hass).async_update_entity(ENTITY, disabled_by=None)
    await hass.config_entries.async_reload(loaded_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY) is not None

    await hass.services.async_call(
        "button", "press", {"entity_id": ENTITY}, blocking=True
    )
    await wait_for(lambda: "accessControl.destroy" in fake_vto.methods)
    by_method = {m["method"]: m for m in fake_vto.received}
    assert by_method["accessControl.factory.instance"]["params"] == {"channel": 0}
    assert by_method["accessControl.openDoor"]["params"] == {
        "DoorIndex": 0,
        "ShortNumber": "HA",
    }
