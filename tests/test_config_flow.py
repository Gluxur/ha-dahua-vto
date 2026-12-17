"""Tests for the config, reauth, reconfigure and options flows."""

from unittest.mock import patch

import pytest
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dahua_vto.const import (
    CONF_CONFIG_MANAGER_ATTACH,
    CONF_RECONNECT_DELAY,
    DOMAIN,
)


@pytest.fixture(autouse=True)
def no_setup():
    with patch(
        "custom_components.dahua_vto.async_setup_entry", return_value=True, create=True
    ):
        yield


def user_input(vto, **overrides):
    data = {
        CONF_HOST: "127.0.0.1",
        CONF_PORT: vto.port,
        CONF_USERNAME: "admin",
        CONF_PASSWORD: vto.password,
    }
    data.update(overrides)
    return data


def existing_entry(hass, vto, **data_overrides) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Dahua VTO",
        unique_id="FAKE123",
        data=user_input(vto, **data_overrides),
        options={CONF_CONFIG_MANAGER_ATTACH: True, CONF_RECONNECT_DELAY: 10},
    )
    entry.add_to_hass(hass)
    return entry


async def test_user_flow_creates_entry(hass: HomeAssistant, fake_vto):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input(fake_vto)
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Dahua VTO"
    assert result["data"] == user_input(fake_vto)
    assert result["options"] == {
        CONF_CONFIG_MANAGER_ATTACH: True,
        CONF_RECONNECT_DELAY: 10,
    }
    assert result["result"].unique_id == "FAKE123"


async def test_user_flow_invalid_auth(hass: HomeAssistant, fake_vto):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input(fake_vto, password="bad")
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input(fake_vto)
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_cannot_connect(hass: HomeAssistant, fake_vto):
    port = fake_vto.port
    await fake_vto.stop()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input(fake_vto, **{CONF_PORT: port})
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    await fake_vto.start()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input(fake_vto)
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_unknown_error(hass: HomeAssistant, fake_vto):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with patch(
        "custom_components.dahua_vto.config_flow.async_validate_input",
        side_effect=RuntimeError,
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input(fake_vto)
        )
    assert result["errors"] == {"base": "unknown"}


async def test_user_flow_already_configured_updates_host(
    hass: HomeAssistant, fake_vto
):
    entry = existing_entry(hass, fake_vto, **{CONF_HOST: "localhost"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input(fake_vto)
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == "127.0.0.1"


async def test_reauth_flow_updates_password(hass: HomeAssistant, fake_vto):
    entry = existing_entry(hass, fake_vto, **{CONF_PASSWORD: "old"})
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "bad"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: fake_vto.password}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == fake_vto.password


async def test_reconfigure_flow_updates_host(hass: HomeAssistant, fake_vto):
    entry = existing_entry(hass, fake_vto, **{CONF_HOST: "localhost"})
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input(fake_vto)
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == "127.0.0.1"


async def test_reconfigure_wrong_device(hass: HomeAssistant, fake_vto):
    entry = existing_entry(hass, fake_vto)
    fake_vto.serial = "OTHER"
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input(fake_vto)
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"


async def test_options_flow(hass: HomeAssistant, fake_vto):
    entry = existing_entry(hass, fake_vto)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    with pytest.raises(vol.Invalid):
        await hass.config_entries.options.async_configure(
            result["flow_id"],
            {CONF_CONFIG_MANAGER_ATTACH: True, CONF_RECONNECT_DELAY: 0},
        )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_CONFIG_MANAGER_ATTACH: False, CONF_RECONNECT_DELAY: 30},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {
        CONF_CONFIG_MANAGER_ATTACH: False,
        CONF_RECONNECT_DELAY: 30,
    }
