"""Tests for the doorbell event entity."""

from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.dahua_vto.const import DOMAIN
from custom_components.dahua_vto.event import is_ring

from .conftest import wait_for

ENTITY = "event.dahua_vto_doorbell"


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        ({"Code": "BackKeyLight", "Data": {"State": 1}}, True),
        ({"Code": "BackKeyLight", "Data": {"State": 2}}, True),
        ({"Code": "BackKeyLight", "Data": {"State": "1"}}, True),
        ({"Code": "BackKeyLight", "Data": {"State": 0}}, False),
        ({"Code": "BackKeyLight", "Data": {"State": 3}}, False),
        ({"Code": "BackKeyLight"}, False),
        ({"Code": "BackKeyLight", "Data": "x"}, False),
        ({"Code": "BackKeyLight", "Data": {"State": "abc"}}, False),
        ({"Code": "BackKeyLight", "Data": {"State": None}}, False),
        ({"Code": "Invite", "Data": {"State": 1}}, False),
        (None, False),
        ("BackKeyLight", False),
    ],
)
def test_is_ring_cases(event, expected):
    assert is_ring(event) is expected


async def test_doorbell_entity_triggers(hass: HomeAssistant, fake_vto, loaded_entry):
    state = hass.states.get(ENTITY)
    assert state is not None
    assert state.state == "unknown"
    fake_vto.push_event({"Code": "BackKeyLight", "Data": {"State": 1}})
    await wait_for(lambda: hass.states.get(ENTITY).state != "unknown")
    assert hass.states.get(ENTITY).attributes["event_type"] == "ring"
    assert hass.states.get(ENTITY).attributes["device_class"] == "doorbell"


async def test_doorbell_ignores_other_events(
    hass: HomeAssistant, fake_vto, loaded_entry
):
    events = async_capture_events(hass, DOMAIN)
    fake_vto.push_event({"Code": "BackKeyLight", "Data": {"State": 0}})
    fake_vto.push_event({"Code": "VideoMotion", "Data": {}})
    await wait_for(lambda: len(events) == 2)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "unknown"


async def test_doorbell_debounce(hass: HomeAssistant, fake_vto, loaded_entry):
    now = [1000.0]
    changes = []
    hass.bus.async_listen(
        "state_changed",
        lambda e: changes.append(e) if e.data["entity_id"] == ENTITY else None,
    )
    ring = {"Code": "BackKeyLight", "Data": {"State": 1}}
    with patch(
        "custom_components.dahua_vto.event.monotonic", side_effect=lambda: now[0]
    ):
        fake_vto.push_event(ring)
        await wait_for(lambda: len(changes) == 1)
        now[0] += 1
        fake_vto.push_event(dict(ring))
        events = async_capture_events(hass, DOMAIN)
        await wait_for(lambda: len(events) == 1)
        await hass.async_block_till_done()
        assert len(changes) == 1
        now[0] += 6
        fake_vto.push_event(dict(ring))
        await wait_for(lambda: len(changes) == 2)


async def test_bus_event_still_fired_for_ring(
    hass: HomeAssistant, fake_vto, loaded_entry
):
    events = async_capture_events(hass, DOMAIN)
    fake_vto.push_event({"Code": "BackKeyLight", "Data": {"State": 1}})
    await wait_for(lambda: len(events) == 1)
    assert events[0].data["Code"] == "BackKeyLight"
    assert events[0].data["entity_id"] == "sensor.dahua_vto"
