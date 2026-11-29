"""Audio Selector select entity."""

from typing import TYPE_CHECKING, override

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import async_onkyo_device
from .audio_selector import AudioSelector
from .const import DOMAIN, OPTION_AUDIO_SELECTORS
from .coordinator import AudioSelectorCoordinator

if TYPE_CHECKING:
    from . import OnkyoExtrasConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OnkyoExtrasConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Audio Selector entity."""
    enabled = entry.options.get(OPTION_AUDIO_SELECTORS)
    async_add_entities(
        [
            AudioSelectorSelect(
                entry.runtime_data,
                enabled=(
                    list(AudioSelector)
                    if enabled is None
                    else [AudioSelector.from_option(option) for option in enabled]
                ),
            )
        ]
    )


class AudioSelectorSelect(CoordinatorEntity[AudioSelectorCoordinator], SelectEntity):
    """Audio Selector of the receiver's current input."""

    _attr_has_entity_name = True
    _attr_translation_key = "audio_selector"

    def __init__(
        self, coordinator: AudioSelectorCoordinator, enabled: list[AudioSelector]
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        info = coordinator.info
        self._enabled = enabled
        self._attr_unique_id = f"{info.identifier}-audio_selector"
        if (
            device := async_onkyo_device(coordinator.hass, info.identifier)
        ) is not None:
            self.device_entry = device
        else:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, info.identifier)},
                name=info.model_name,
                model_id=info.model_name,
            )

    @property
    @override
    def available(self) -> bool:
        """Available while connected to the receiver."""
        return self.coordinator.connected

    @property
    @override
    def options(self) -> list[str]:
        """Enabled values, plus the current one if it was trimmed away.

        The receiver can report a value the user hid (set on the remote),
        and the state has to stay one of the options.
        """
        current = self.coordinator.data
        return [
            value.option
            for value in AudioSelector
            if value in self._enabled or value is current
        ]

    @property
    @override
    def current_option(self) -> str | None:
        """Current input's Audio Selector, None while unknown."""
        current = self.coordinator.data
        return None if current is None else current.option

    @override
    async def async_select_option(self, option: str) -> None:
        """Set the Audio Selector of the current input."""
        try:
            await self.coordinator.async_select(AudioSelector.from_option(option))
        except ConnectionError as err:
            raise HomeAssistantError(str(err)) from err
