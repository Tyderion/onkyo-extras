"""Connection to the receiver and the Audio Selector state."""

import asyncio
from datetime import datetime
import logging

import aioonkyo
from aioonkyo import Instruction, Receiver, ReceiverInfo, Status, Zone, status
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from . import audio_selector
from .audio_selector import AudioSelector
from .const import POWER_ON_QUERY_DELAY, RECONNECT_DELAY

_LOGGER = logging.getLogger(__name__)


class AudioSelectorCoordinator(DataUpdateCoordinator[AudioSelector | None]):
    """Holds one connection to the receiver and its Audio Selector.

    The setting is stored per input on the receiver, so it is queried again
    whenever the main zone changes input or powers on. Data is None while the
    value is unknown: disconnected, standby (`N/A`), or a code not in the list.
    """

    config_entry: ConfigEntry

    def __init__(
        self, hass: HomeAssistant, config_entry: ConfigEntry, info: ReceiverInfo
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"onkyo_extras {info.host}",
            update_interval=None,
        )
        self.info = info
        self.data = None
        self.connected = False
        self._receiver: Receiver | None = None
        self._query_unsub: CALLBACK_TYPE | None = None
        config_entry.async_on_unload(self._cancel_delayed_query)

    @callback
    def async_start(self) -> None:
        """Start the connection loop for the lifetime of the config entry."""
        self.config_entry.async_create_background_task(
            self.hass, self._run(), f"onkyo_extras connection {self.info.host}"
        )

    async def _run(self) -> None:
        """Keep a connection open, reconnecting after any failure."""
        while True:
            try:
                async with aioonkyo.connect(self.info, retry=True) as receiver:
                    self._receiver = receiver
                    self.connected = True
                    _LOGGER.debug("Connected to %s", self.info.host)
                    await self._write(audio_selector.query())
                    self.async_update_listeners()
                    while (message := await receiver.read()) is not None:
                        await self._handle(message)
            except asyncio.CancelledError:
                raise
            except Exception:
                # aioonkyo re-raises unparsable messages after disconnecting,
                # so any error here means the connection is gone.
                _LOGGER.warning(
                    "Connection to %s failed, reconnecting",
                    self.info.host,
                    exc_info=True,
                )
            finally:
                self._receiver = None
                self.connected = False
                self._cancel_delayed_query()
                self.async_set_updated_data(None)
            await asyncio.sleep(RECONNECT_DELAY)

    async def _handle(self, message: Status) -> None:
        """Process one message from the receiver."""
        match message:
            case status.Raw(raw_code=audio_selector.CODE, parameter=parameter):
                self.async_set_updated_data(AudioSelector.parse(parameter))
            case status.InputSource(zone=Zone.MAIN):
                await self._write(audio_selector.query())
            case status.Power(zone=Zone.MAIN, param=status.Power.Param.ON):
                self._query_delayed(POWER_ON_QUERY_DELAY)

    async def async_select(self, value: AudioSelector) -> None:
        """Set the Audio Selector of the current input.

        The state follows the receiver's reply, not the request.
        """
        await self._write(audio_selector.command(value))

    async def _write(self, message: Instruction) -> None:
        if self._receiver is None:
            raise ConnectionError(f"Not connected to {self.info.host}")
        await self._receiver.write(message)

    @callback
    def _query_delayed(self, delay: float) -> None:
        """Query after a delay, restarting any pending one."""
        self._cancel_delayed_query()

        async def query(_now: datetime) -> None:
            self._query_unsub = None
            if self._receiver is not None:
                await self._write(audio_selector.query())

        self._query_unsub = async_call_later(self.hass, delay, query)

    @callback
    def _cancel_delayed_query(self) -> None:
        if self._query_unsub is not None:
            self._query_unsub()
            self._query_unsub = None

    async def _async_update_data(self) -> AudioSelector | None:
        """Ask the receiver; the reply arrives as a pushed message."""
        if self._receiver is not None:
            await self._write(audio_selector.query())
        return self.data
