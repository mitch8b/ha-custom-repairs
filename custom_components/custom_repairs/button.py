"""Mark done button for reminders."""

from __future__ import annotations

from datetime import date

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import SOURCE_ACTION, SOURCE_BUTTON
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
            [MarkDoneButton(manager, reminder, "mark_done")],
            config_subentry_id=reminder.subentry_id,
        )


class MarkDoneButton(ReminderEntity, ButtonEntity):
    """Press to mark the reminder done today."""

    async def async_press(self) -> None:
        await self.manager.async_mark_done(self.reminder.subentry_id, SOURCE_BUTTON)

    async def async_mark_done(self, date: date | None = None) -> None:
        """Handle the custom_repairs.mark_done action."""
        await self.manager.async_mark_done(
            self.reminder.subentry_id, SOURCE_ACTION, day=date
        )
