"""Diagnostics for Custom Repairs."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_NOTIFY
from .reminder import CustomRepairsConfigEntry

# The notify action is usually named after a person's phone.
TO_REDACT = {CONF_NOTIFY}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: CustomRepairsConfigEntry
) -> dict[str, Any]:
    """Return each reminder's settings and current state."""
    today = dt_util.now().date()
    return {
        "reminders": [
            {
                "subentry_id": reminder.subentry_id,
                "name": reminder.name,
                "settings": async_redact_data(dict(reminder.subentry.data), TO_REDACT),
                "last_done": reminder.last_done.isoformat(),
                "marked_at": reminder.marked_at.isoformat() if reminder.marked_at else None,
                "next_due": reminder.next_due().isoformat(),
                "status": reminder.status(today),
            }
            for reminder in entry.runtime_data.reminders.values()
        ]
    }
