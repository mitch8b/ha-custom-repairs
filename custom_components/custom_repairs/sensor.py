"""Age, next due and status sensors for reminders."""

from __future__ import annotations

from datetime import date

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import STATUSES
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
            [
                AgeSensor(manager, reminder, "age"),
                NextDueSensor(manager, reminder, "next_due"),
                StatusSensor(manager, reminder, "status"),
            ],
            config_subentry_id=reminder.subentry_id,
        )


class AgeSensor(ReminderEntity, SensorEntity):
    """Days since last done."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.DAYS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    @property
    def native_value(self) -> int:
        return self.reminder.age(dt_util.now().date())


class NextDueSensor(ReminderEntity, SensorEntity):
    """Date the task is next due."""

    _attr_device_class = SensorDeviceClass.DATE

    @property
    def native_value(self) -> date:
        return self.reminder.next_due()


class StatusSensor(ReminderEntity, SensorEntity):
    """ok / due_soon / overdue. Trigger automations on this."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATUSES

    @property
    def native_value(self) -> str:
        return self.reminder.status(dt_util.now().date())
