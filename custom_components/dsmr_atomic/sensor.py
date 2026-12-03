"""Publish a validated sample from DSMR's existing telegram dispatch."""

from datetime import datetime, timezone
import logging

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import (
    ConfigEntryChange,
    ConfigEntryState,
    SIGNAL_CONFIG_ENTRY_CHANGED,
)
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_call_later

from .atomic_sample import SampleTracker
from .const import CONF_DSMR_ENTRY

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    """Create one subscriber, not another meter reader."""
    source = hass.config_entries.async_get_entry(entry.data[CONF_DSMR_ENTRY])
    async_add_entities([AtomicGridSensor(source)])


class AtomicGridSensor(SensorEntity):
    """Expose the current whole-telegram grid sample."""

    _attr_name = "DSMR atomic grid sample"
    _attr_should_poll = False
    _attr_force_update = True

    def __init__(self, source):
        self._source = source
        self._attr_unique_id = f"{source.entry_id}_atomic_grid_sample"
        self.tracker = SampleTracker()
        self._cancel_expiry = None

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, f"dsmr_telegram_{self._source.entry_id}", self._telegram
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._source_changed
            )
        )

    async def async_will_remove_from_hass(self):
        self._cancel_timer()
        await super().async_will_remove_from_hass()

    def _cancel_timer(self):
        if self._cancel_expiry:
            self._cancel_expiry()
            self._cancel_expiry = None

    @callback
    def _source_changed(self, change, entry):
        if entry.entry_id == self._source.entry_id and (
            change == ConfigEntryChange.REMOVED or entry.state != ConfigEntryState.LOADED
        ):
            self._reject("transport_unavailable")

    @callback
    def _telegram(self, telegram):
        if self._source.state != ConfigEntryState.LOADED or telegram is None:
            self._reject("transport_unavailable")
            return
        previous_error = self.tracker.error
        self.tracker.accept(telegram, datetime.now(timezone.utc))
        self._cancel_timer()
        if self.tracker.error:
            if self.tracker.error != previous_error:
                _LOGGER.warning("Atomic DSMR sample rejected: %s", self.tracker.error)
        else:
            stamp = datetime.fromisoformat(self.tracker.attributes["meter_timestamp"])
            remaining = 30 - (datetime.now(timezone.utc) - stamp).total_seconds()
            self._cancel_expiry = async_call_later(
                self.hass, max(0, min(30, remaining)), self._expire
            )
        self.async_write_ha_state()

    @callback
    def _reject(self, reason):
        self._cancel_timer()
        if self.tracker.error != reason:
            _LOGGER.warning("Atomic DSMR sample rejected: %s", reason)
        self.tracker.reject(reason)
        self.async_write_ha_state()

    @callback
    def _expire(self, _now):
        self._cancel_expiry = None
        self._reject("sample_expired")

    @property
    def available(self):
        return self.tracker.error is None

    @property
    def native_value(self):
        return self.tracker.sequence if self.available else None

    @property
    def extra_state_attributes(self):
        return dict(self.tracker.attributes)
