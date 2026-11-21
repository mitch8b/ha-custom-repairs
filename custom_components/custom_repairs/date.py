"""Last done date for reminders (editable)."""

from __future__ import annotations

from datetime import date

from homeassistant.components.date import DateEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import SOURCE_DATE
from .entity import ReminderEntity
from .reminder import CustomRepairsConfigEntry

# Entities are pushed by the manager and never poll.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CustomRepairsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    for reminder in manager.reminders.values():
        async_add_entities(
            [LastDoneDate(manager, reminder, "last_done")],
            config_subentry_id=reminder.subentry_id,
        )


class LastDoneDate(ReminderEntity, DateEntity):
    """When the task was last done. Editing it corrects the date."""

    @property
    def native_value(self) -> date:
        return self.reminder.last_done

    async def async_set_value(self, value: date) -> None:
        await self.manager.async_mark_done(
            self.reminder.subentry_id, SOURCE_DATE, day=value
        )
