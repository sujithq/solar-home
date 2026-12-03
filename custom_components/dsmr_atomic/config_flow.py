"""Select the existing DSMR reader."""

import probatio

from homeassistant import config_entries
from .const import CONF_DSMR_ENTRY, DOMAIN


class AtomicConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure one subscriber per DSMR config entry."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        entries = {
            entry.entry_id: entry.title
            for entry in self.hass.config_entries.async_entries(
                "dsmr", include_ignore=False, include_disabled=False
            )
        }
        if not entries:
            return self.async_abort(reason="no_dsmr")
        if user_input is not None:
            source_id = user_input[CONF_DSMR_ENTRY]
            if source_id not in entries:
                return self.async_abort(reason="no_dsmr")
            await self.async_set_unique_id(source_id)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"Atomic grid sample: {entries[source_id]}",
                data={CONF_DSMR_ENTRY: source_id},
            )
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {probatio.Required(CONF_DSMR_ENTRY): probatio.In(entries)}
            ),
        )
