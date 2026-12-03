"""Subscribe to telegrams from a reviewed built-in DSMR integration."""

import hashlib
from pathlib import Path

from homeassistant import const as ha_const
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_integration

from .const import CONF_DSMR_ENTRY, SENSOR_SHA256, SUPPORTED_VERSION


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Verify compatibility before migrating or starting the publisher."""
    if ha_const.__version__ != SUPPORTED_VERSION:
        raise ConfigEntryError(f"DSMR atomic requires Home Assistant {SUPPORTED_VERSION}")
    integration = await async_get_integration(hass, "dsmr")
    if not integration.is_built_in:
        raise ConfigEntryError("DSMR atomic requires the reviewed built-in DSMR integration")
    sensor = await integration.async_get_platform("sensor")
    checksum = await hass.async_add_executor_job(
        lambda: hashlib.sha256(Path(sensor.__file__).read_bytes()).hexdigest()
    )
    if checksum != SENSOR_SHA256:
        raise ConfigEntryError("Unreviewed DSMR sensor source; atomic publisher disabled")

    source_id = entry.data[CONF_DSMR_ENTRY]
    source = hass.config_entries.async_get_entry(source_id)
    if source is None or source.domain != "dsmr":
        raise ConfigEntryError("The selected DSMR config entry no longer exists")

    registry = er.async_get(hass)
    unique_id = f"{source_id}_atomic_grid_sample"
    old_id = registry.async_get_entity_id("sensor", "dsmr", unique_id)
    new_id = registry.async_get_entity_id("sensor", "dsmr_atomic", unique_id)
    if old_id and new_id:
        raise ConfigEntryError("Conflicting atomic sensor registry entries require manual review")
    if old_id:
        old = registry.async_get(old_id)
        if old is None or old.config_entry_id != source_id:
            raise ConfigEntryError("The old atomic sensor does not belong to the selected DSMR entry")
        registry.async_update_entity_platform(
            old_id, "dsmr_atomic", new_config_entry_id=entry.entry_id
        )

    await hass.config_entries.async_forward_entry_setups(entry, [Platform.SENSOR])


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Unload the publisher without unloading DSMR."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, [Platform.SENSOR])
