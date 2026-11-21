"""Base entity for reminder entities."""

from __future__ import annotations

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import CONF_DEVICE_ID, DOMAIN
from .reminder import Reminder, ReminderManager, signal_update

# Entity names when the reminder has its own device ("Furnace filter" + "Age")
# versus when linked to an existing device ("Thermostat" + "Furnace filter age").


@callback
def async_linked_device(hass: HomeAssistant, reminder: Reminder) -> dr.DeviceEntry | None:
    """Return the existing device the reminder is shown on, if any.

    None when no device was chosen, or the chosen one no longer exists; the
    reminder then has its own device.
    """
    device_id = reminder.subentry.data.get(CONF_DEVICE_ID)
    return dr.async_get(hass).async_get(device_id) if device_id else None


class ReminderEntity(Entity):
    """An entity belonging to one reminder."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: ReminderManager, reminder: Reminder, key: str) -> None:
        self.manager = manager
        self.reminder = reminder
        self._attr_unique_id = f"{reminder.subentry_id}_{key}"
        self._attr_translation_key = key

        device = async_linked_device(manager.hass, reminder)
        if device is not None:
            # Linked to an existing device: say which reminder this entity is for.
            self.device_entry = device
            self._attr_translation_key = f"linked_{key}"
            self._attr_translation_placeholders = {"name": reminder.name}
        else:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, reminder.subentry_id)},
                name=reminder.name,
                entry_type=DeviceEntryType.SERVICE,
                manufacturer="Custom Repairs",
                model="Reminder",
            )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                signal_update(self.manager.entry.entry_id),
                self.async_write_ha_state,
            )
        )
