"""Constants for the Dahua VTO integration."""

from typing import Final

DOMAIN: Final = "dahua_vto"
DEFAULT_NAME: Final = "Dahua VTO"
DEFAULT_PORT: Final = 5000
DEFAULT_RECONNECT_DELAY: Final = 10
DEFAULT_KEEPALIVE: Final = 60
SERVICE_DEFAULT_TIMEOUT: Final = 5
RING_DEBOUNCE: Final = 5

CONF_CONFIG_MANAGER_ATTACH: Final = "config_manager_attach"
CONF_RECONNECT_DELAY: Final = "reconnect_delay"

# Format with the config entry id.
SIGNAL_CONNECTION: Final = "dahua_vto_connection_{}"
SIGNAL_EVENT: Final = "dahua_vto_event_{}"
