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

from .const import CONF_DSMR_ENTRY, REVIEWED_DSMR_SENSOR_CONTRACTS


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Verify compatibility before migrating or starting the publisher."""
    core_version = ha_const.__version__
    integration = await async_get_integration(hass, "dsmr")
    if not integration.is_built_in:
        raise ConfigEntryError(
            "DSMR atomic requires the built-in DSMR integration; "
            f"Home Assistant Core {core_version} is using a custom DSMR override"
        )
    sensor = await integration.async_get_platform("sensor")
    sensor_file = getattr(sensor, "__file__", None)
    if not sensor_file:
        raise ConfigEntryError(
            "Cannot verify the built-in DSMR contract on Home Assistant Core "
            f"{core_version}: sensor.py SHA-256 is unavailable"
        )
    try:
        checksum = await hass.async_add_executor_job(
            lambda: hashlib.sha256(Path(sensor_file).read_bytes()).hexdigest()
        )
    except OSError as err:
        raise ConfigEntryError(
            "Cannot verify the built-in DSMR contract on Home Assistant Core "
            f"{core_version}: sensor.py SHA-256 is unavailable "
            f"({type(err).__name__})"
        ) from err
    if checksum not in REVIEWED_DSMR_SENSOR_CONTRACTS:
        raise ConfigEntryError(
            f"Unreviewed DSMR sensor.py on Home Assistant Core {core_version}: "
            f"observed SHA-256 {checksum}; DSMR atomic is disabled until this "
            "dispatcher and lifecycle contract is reviewed"
        )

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
