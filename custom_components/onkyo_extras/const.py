"""Constants for Onkyo Extras."""

from typing import Final

DOMAIN: Final = "onkyo_extras"

# The core integration this one sits next to.
ONKYO_DOMAIN: Final = "onkyo"

OPTION_AUDIO_SELECTORS: Final = "audio_selectors"

INTERVIEW_TIMEOUT: Final = 5
# The receiver answers queries only once it has finished powering on.
POWER_ON_QUERY_DELAY: Final = 4
RECONNECT_DELAY: Final = 5
# Silence after which the connection is probed with a query.
IDLE_TIMEOUT: Final = 120
