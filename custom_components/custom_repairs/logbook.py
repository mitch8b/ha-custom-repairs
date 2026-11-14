"""Logbook entries for reminders: who or what marked one done."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.components.logbook import (
    LOGBOOK_ENTRY_MESSAGE,
    LOGBOOK_ENTRY_NAME,
    LazyEventPartialState,
)
from homeassistant.core import HomeAssistant, callback

from .const import (
    DOMAIN,
    EVENT_REMINDER_DONE,
    SOURCE_ACTION,
    SOURCE_BUTTON,
    SOURCE_DATE,
    SOURCE_NOTIFICATION,
    SOURCE_REPAIRS,
    SOURCE_SENSOR,
)

_SOURCES = {
    SOURCE_BUTTON: "with the Mark done button",
    SOURCE_DATE: "by changing the Last done date",
    SOURCE_REPAIRS: "from Repairs",
    SOURCE_NOTIFICATION: "from a notification",
    SOURCE_ACTION: "by the mark done action",
}


@callback
def async_describe_events(
    hass: HomeAssistant,
    async_describe_event: Callable[
        [str, str, Callable[[LazyEventPartialState], dict[str, Any]]], None
    ],
) -> None:
    @callback
    def describe(event: LazyEventPartialState) -> dict[str, Any]:
        data = event.data
        source = data.get("source")
        if source == SOURCE_SENSOR:
            how = f"automatically ({data.get('source_name')} was triggered)"
        else:
            how = _SOURCES.get(source, "")
        message = f"marked done for {data.get('last_done')} {how}".strip()
        return {LOGBOOK_ENTRY_NAME: data.get("name"), LOGBOOK_ENTRY_MESSAGE: message}

    async_describe_event(DOMAIN, EVENT_REMINDER_DONE, describe)
