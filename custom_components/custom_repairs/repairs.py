"""Fix flows for Custom Repairs issues."""

from __future__ import annotations

from typing import Any

from homeassistant import data_entry_flow
from homeassistant.components.repairs import ConfirmRepairFlow, RepairsFlow
from homeassistant.core import HomeAssistant

from .const import ATTR_ISSUE_ID, EVENT_ISSUE_FIXED, SOURCE_REPAIRS
from .reminder import get_manager


class EventConfirmRepairFlow(ConfirmRepairFlow):
    """Confirm step that fires an event, so an automation can react to the fix.

    Home Assistant deletes the issue itself once the flow finishes.
    """

    async def async_step_confirm(
        self, user_input: dict[str, str] | None = None
    ) -> data_entry_flow.FlowResult:
        if user_input is not None:
            self.hass.bus.async_fire(EVENT_ISSUE_FIXED, {ATTR_ISSUE_ID: self.issue_id})
        return await super().async_step_confirm(user_input)


class ReminderDoneRepairFlow(EventConfirmRepairFlow):
    """Submit marks the reminder done."""

    def __init__(self, subentry_id: str) -> None:
        self.subentry_id = subentry_id

    async def async_step_confirm(
        self, user_input: dict[str, str] | None = None
    ) -> data_entry_flow.FlowResult:
        if user_input is not None:
            manager = get_manager(self.hass)
            if manager is not None and self.subentry_id in manager.reminders:
                await manager.async_mark_done(self.subentry_id, SOURCE_REPAIRS)
        return await super().async_step_confirm(user_input)


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, Any] | None,
) -> RepairsFlow:
    """Create the fix flow for an issue."""
    if data and (subentry_id := data.get("subentry_id")):
        return ReminderDoneRepairFlow(str(subentry_id))
    return EventConfirmRepairFlow()
