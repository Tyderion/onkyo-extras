"""Audio Selector (eISCP `SLA`), which aioonkyo does not model yet.

aioonkyo passes codes it does not know through as raw messages, so the
selector is sent and read as `instruction.Raw` / `status.Raw` with the
typed wrapper below on top.
"""

from enum import StrEnum
from typing import Final

from aioonkyo import instruction

CODE: Final = b"SLA"
_QUERY: Final = b"QSTN"


class AudioSelector(StrEnum):
    """Audio Selector values, as the receiver encodes them."""

    AUTO = "00"
    MULTICHANNEL = "01"
    ANALOG = "02"
    ILINK = "03"
    HDMI = "04"
    COAX_OPTICAL = "05"
    BALANCE = "06"
    ARC = "07"
    NONE = "0F"

    @property
    def option(self) -> str:
        """Option key, also the translation key of its label."""
        return self.name.lower()

    @classmethod
    def from_option(cls, option: str) -> AudioSelector:
        """Value for an option key."""
        return cls[option.upper()]

    @classmethod
    def parse(cls, parameter: bytes) -> AudioSelector | None:
        """Value of a status parameter; None for N/A or an unknown code."""
        try:
            return cls(parameter.decode("ascii").upper())
        except UnicodeDecodeError, ValueError:
            return None


def command(value: AudioSelector) -> instruction.Raw:
    """Instruction that sets the Audio Selector of the current input."""
    return instruction.Raw(CODE, value.value.encode("ascii"))


def query() -> instruction.Raw:
    """Instruction that asks for the Audio Selector of the current input."""
    return instruction.Raw(CODE, _QUERY)
