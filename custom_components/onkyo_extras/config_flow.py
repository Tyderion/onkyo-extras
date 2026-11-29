"""Config flow for Onkyo Extras."""

from typing import Any, override

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)
import probatio

from . import async_interview
from .audio_selector import ALL_OPTIONS
from .const import DOMAIN, ONKYO_DOMAIN, OPTION_AUDIO_SELECTORS

CONF_ONKYO_ENTRY = "onkyo_entry"
MANUAL = "manual"


def _audio_selectors_schema(current: list[str]) -> probatio.Schema:
    """Value list shared by setup and options, with current values ticked."""
    return probatio.Schema(
        {
            probatio.Required(OPTION_AUDIO_SELECTORS, default=current): SelectSelector(
                SelectSelectorConfig(
                    options=ALL_OPTIONS,
                    multiple=True,
                    mode=SelectSelectorMode.LIST,
                    translation_key=OPTION_AUDIO_SELECTORS,
                )
            )
        }
    )


class OnkyoExtrasConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up Onkyo Extras for a receiver."""

    VERSION = 1

    _host: str
    _title: str

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a receiver the core onkyo integration already knows."""
        configured = self._async_current_ids(include_ignore=False)
        receivers = [
            entry
            for entry in self.hass.config_entries.async_entries(
                ONKYO_DOMAIN, include_ignore=False
            )
            if entry.unique_id is not None
            and entry.unique_id not in configured
            and CONF_HOST in entry.data
        ]
        if not receivers:
            return await self.async_step_manual()

        errors: dict[str, str] = {}
        if user_input is not None:
            choice = user_input[CONF_ONKYO_ENTRY]
            if choice == MANUAL:
                return await self.async_step_manual()
            onkyo_entry = next((e for e in receivers if e.entry_id == choice), None)
            if onkyo_entry is None:
                # Set up by another flow or removed since the form was shown.
                return await self.async_step_user()
            if await self._async_identify(onkyo_entry.data[CONF_HOST]):
                return await self.async_step_audio_selectors()
            errors["base"] = "cannot_connect"

        options = [
            SelectOptionDict(value=entry.entry_id, label=entry.title)
            for entry in receivers
        ]
        options.append(SelectOptionDict(value=MANUAL, label=MANUAL))
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_ONKYO_ENTRY): SelectSelector(
                        SelectSelectorConfig(
                            options=options,
                            mode=SelectSelectorMode.LIST,
                            translation_key="onkyo_entry",
                        )
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Enter the receiver's host."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if await self._async_identify(user_input[CONF_HOST]):
                return await self.async_step_audio_selectors()
            errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id="manual",
            data_schema=probatio.Schema({probatio.Required(CONF_HOST): TextSelector()}),
            errors=errors,
        )

    async def async_step_audio_selectors(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose which Audio Selector values the receiver has."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[OPTION_AUDIO_SELECTORS]:
                return self.async_create_entry(
                    title=self._title, data={CONF_HOST: self._host}, options=user_input
                )
            errors[OPTION_AUDIO_SELECTORS] = "empty_selection"
        return self.async_show_form(
            step_id="audio_selectors",
            data_schema=_audio_selectors_schema(ALL_OPTIONS),
            errors=errors,
        )

    async def _async_identify(self, host: str) -> bool:
        """Interview the receiver at host; False if it does not answer.

        Aborts when the receiver already has an entry, found by its
        identifier, which is the same unique ID the core integration uses.
        """
        try:
            info = await async_interview(host)
        except TimeoutError, OSError:
            return False
        await self.async_set_unique_id(info.identifier)
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        self._host = host
        self._title = info.model_name
        return True

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> OnkyoExtrasOptionsFlow:
        """Options: which Audio Selector values to offer."""
        return OnkyoExtrasOptionsFlow()


class OnkyoExtrasOptionsFlow(OptionsFlowWithReload):
    """Choose the Audio Selector values the select entity offers."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the value list."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[OPTION_AUDIO_SELECTORS]:
                return self.async_create_entry(data=user_input)
            errors[OPTION_AUDIO_SELECTORS] = "empty_selection"

        current = self.config_entry.options.get(OPTION_AUDIO_SELECTORS, ALL_OPTIONS)
        return self.async_show_form(
            step_id="init",
            data_schema=_audio_selectors_schema(current),
            errors=errors,
        )
