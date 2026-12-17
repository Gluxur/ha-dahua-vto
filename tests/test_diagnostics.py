"""Tests for diagnostics."""

from homeassistant.core import HomeAssistant

from custom_components.dahua_vto.diagnostics import (
    async_get_config_entry_diagnostics,
)


async def test_diagnostics_redacts(hass: HomeAssistant, loaded_entry):
    result = await async_get_config_entry_diagnostics(hass, loaded_entry)
    data = result["entry"]["data"]
    assert data["password"] == "**REDACTED**"
    assert data["username"] == "**REDACTED**"
    assert data["host"] == "**REDACTED**"
    assert result["connected"] is True
    assert result["system_info"]["serialNumber"] == "FAKE123"
