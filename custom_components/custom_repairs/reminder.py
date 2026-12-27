"""Built-in maintenance reminders, one per config subentry."""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from datetime import date, datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DONE_COOLDOWN_HOURS,
    CONF_DONE_ENTITY,
    CONF_DONE_FOR,
    CONF_DONE_MODE,
    CONF_DONE_ONLY_WHEN_DUE,
    CONF_DONE_STATE,
    CONF_INITIAL_LAST_DONE,
    CONF_INTERVAL_DAYS,
    CONF_NOTIFY,
    CONF_NOTIFY_REPEAT_DAYS,
    CONF_NOTIFY_TIME,
    CONF_SEVERITY,
    CONF_WARN_DAYS_BEFORE,
    DEFAULT_DONE_COOLDOWN_HOURS,
    DEFAULT_DONE_STATE,
    DEFAULT_NOTIFY_REPEAT_DAYS,
    DEFAULT_NOTIFY_TIME,
    DEFAULT_WARN_DAYS_BEFORE,
    DOMAIN,
    DONE_MODE_ASK,
    DONE_MODE_AUTO,
    EVENT_REMINDER_DONE,
    NOTIFICATION_ACTION_NOT_NOW,
    NOTIFICATION_ACTION_PREFIX,
    NOTIFY_NONE,
    SOURCE_NOTIFICATION,
    SOURCE_SENSOR,
    STATUS_DUE_SOON,
    STATUS_OK,
    STATUS_OVERDUE,
    SUBENTRY_TYPE_REMINDER,
    TRANSLATION_KEY_NOTIFY_MISSING,
    TRANSLATION_KEY_REMINDER_CONFIRM,
    TRANSLATION_KEY_REMINDER_DUE,
)

_LOGGER = logging.getLogger(__name__)

STORAGE_KEY = f"{DOMAIN}.reminders"
STORAGE_VERSION = 1
ISSUE_PREFIX = "reminder_"
MOBILE_APP_PREFIX = "mobile_app_"


def signal_update(entry_id: str) -> str:
    """Dispatcher signal sent when any reminder of an entry changes."""
    return f"{DOMAIN}_{entry_id}_update"


def due_issue_id(subentry_id: str) -> str:
    return f"{ISSUE_PREFIX}{subentry_id.lower()}"


def confirm_issue_id(subentry_id: str) -> str:
    return f"{ISSUE_PREFIX}{subentry_id.lower()}_confirm"


def notify_issue_id(subentry_id: str) -> str:
    return f"{ISSUE_PREFIX}{subentry_id.lower()}_notify"


def notification_action(subentry_id: str) -> str:
    return f"{NOTIFICATION_ACTION_PREFIX}{subentry_id.upper()}"


def _parse_time(value: str) -> tuple[int, int, int]:
    parts = [int(p) for p in value.split(":")] + [0, 0]
    return parts[0], parts[1], parts[2]


@dataclass
class Reminder:
    """One reminder: its settings (subentry) and state (store)."""

    subentry: ConfigSubentry
    last_done: date
    marked_at: datetime | None = None

    @property
    def subentry_id(self) -> str:
        return self.subentry.subentry_id

    @property
    def name(self) -> str:
        return self.subentry.title

    @property
    def interval(self) -> int:
        return int(self.subentry.data[CONF_INTERVAL_DAYS])

    @property
    def warn(self) -> int:
        return int(self.subentry.data.get(CONF_WARN_DAYS_BEFORE, DEFAULT_WARN_DAYS_BEFORE))

    @property
    def notify_service(self) -> str | None:
        value = str(self.subentry.data.get(CONF_NOTIFY) or NOTIFY_NONE)
        # Stored as "notify.<name>"; the action is called as domain + name.
        return None if value == NOTIFY_NONE else value.removeprefix("notify.")

    def age(self, today: date) -> int:
        return (today - self.last_done).days

    def next_due(self) -> date:
        return self.last_done + timedelta(days=self.interval)

    def status(self, today: date) -> str:
        age = self.age(today)
        if age >= self.interval:
            return STATUS_OVERDUE
        if self.warn and age >= self.interval - self.warn:
            return STATUS_DUE_SOON
        return STATUS_OK

    def status_text(self, today: date) -> str:
        over = self.age(today) - self.interval
        if over <= 0:
            return f"{self.name} is due today"
        return f"{self.name} is {over} day{'s' if over != 1 else ''} overdue"


class ReminderManager:
    """Owns all reminders of the config entry: state, Repairs, notifications."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.reminders: dict[str, Reminder] = {}
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._unsubs: list[CALLBACK_TYPE] = []
        self._pending_done: dict[str, CALLBACK_TYPE] = {}

    # ---- lifecycle -------------------------------------------------------

    async def async_setup(self) -> None:
        stored: dict[str, Any] = (await self._store.async_load() or {}).get(
            "reminders", {}
        )
        today = dt_util.now().date()
        for subentry in self.entry.subentries.values():
            if subentry.subentry_type != SUBENTRY_TYPE_REMINDER:
                continue
            saved = stored.get(subentry.subentry_id, {})
            last_done = saved.get("last_done") or subentry.data.get(
                CONF_INITIAL_LAST_DONE
            )
            marked_at = saved.get("marked_at")
            self.reminders[subentry.subentry_id] = Reminder(
                subentry=subentry,
                last_done=date.fromisoformat(last_done) if last_done else today,
                marked_at=dt_util.parse_datetime(marked_at) if marked_at else None,
            )

        self._async_remove_orphan_issues()
        await self._async_save()

        # Status, age and the Repairs text change at local midnight.
        self._unsubs.append(
            async_track_time_change(
                self.hass, self._async_midnight, hour=0, minute=0, second=1
            )
        )
        self._unsubs.append(
            self.hass.bus.async_listen(
                "mobile_app_notification_action", self._async_notification_action
            )
        )
        for reminder in self.reminders.values():
            self._async_track_reminder(reminder)
        self._async_refresh()

    @callback
    def async_unload(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        for cancel in self._pending_done.values():
            cancel()
        self._pending_done.clear()

    @callback
    def _async_track_reminder(self, reminder: Reminder) -> None:
        data = reminder.subentry.data
        if reminder.notify_service:
            hour, minute, second = _parse_time(
                data.get(CONF_NOTIFY_TIME) or DEFAULT_NOTIFY_TIME
            )
            self._unsubs.append(
                async_track_time_change(
                    self.hass,
                    partial(self._async_notify_tick, reminder.subentry_id),
                    hour=hour,
                    minute=minute,
                    second=second,
                )
            )
        if done_entity := data.get(CONF_DONE_ENTITY):
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass,
                    [done_entity],
                    partial(self._async_done_entity_changed, reminder.subentry_id),
                )
            )

    async def _async_save(self) -> None:
        await self._store.async_save(
            {
                "reminders": {
                    sid: {
                        "last_done": r.last_done.isoformat(),
                        "marked_at": r.marked_at.isoformat() if r.marked_at else None,
                    }
                    for sid, r in self.reminders.items()
                }
            }
        )

    @callback
    def _async_remove_orphan_issues(self) -> None:
        """Remove Repairs items of reminders that no longer exist.

        Also drops "notify action missing" items: the reminder may just have
        been reconfigured, and the next failed send raises it again.
        """
        registry = ir.async_get(self.hass)
        known = {due_issue_id(sid) for sid in self.reminders} | {
            confirm_issue_id(sid) for sid in self.reminders
        }
        for domain, issue_id in list(registry.issues):
            if domain == DOMAIN and issue_id.startswith(ISSUE_PREFIX) and issue_id not in known:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    # ---- state -----------------------------------------------------------

    @callback
    def _async_midnight(self, now: datetime) -> None:
        self._async_refresh()

    @callback
    def _async_refresh(self) -> None:
        """Sync Repairs items with current status and tell entities to update."""
        today = dt_util.now().date()
        for reminder in self.reminders.values():
            issue_id = due_issue_id(reminder.subentry_id)
            if reminder.status(today) != STATUS_OVERDUE:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
                continue
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=True,
                is_persistent=True,
                severity=ir.IssueSeverity(reminder.subentry.data.get(CONF_SEVERITY, "warning")),
                translation_key=TRANSLATION_KEY_REMINDER_DUE,
                translation_placeholders={
                    "name": reminder.name,
                    "status": reminder.status_text(today),
                    "last_done": reminder.last_done.isoformat(),
                    "interval": str(reminder.interval),
                },
                data={"subentry_id": reminder.subentry_id},
            )
        async_dispatcher_send(self.hass, signal_update(self.entry.entry_id))

    async def async_mark_done(
        self,
        subentry_id: str,
        source: str,
        *,
        day: date | None = None,
        source_name: str | None = None,
    ) -> None:
        """Mark a reminder done (today by default) and clear its alerts."""
        reminder = self.reminders[subentry_id]
        today = dt_util.now().date()
        if day is not None and day > today:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="future_date",
                translation_placeholders={"name": reminder.name},
            )
        reminder.last_done = day or today
        reminder.marked_at = dt_util.utcnow()
        if cancel := self._pending_done.pop(subentry_id, None):
            cancel()
        ir.async_delete_issue(self.hass, DOMAIN, confirm_issue_id(subentry_id))
        await self._async_save()
        self._async_refresh()
        await self._async_clear_notification(reminder)
        self.hass.bus.async_fire(
            EVENT_REMINDER_DONE,
            {
                "subentry_id": subentry_id,
                "name": reminder.name,
                "last_done": reminder.last_done.isoformat(),
                "source": source,
                "source_name": source_name,
            },
        )

    # ---- notifications ---------------------------------------------------

    async def _async_notify(
        self, reminder: Reminder, title: str, message: str, *, ask: bool = False
    ) -> None:
        service = reminder.notify_service
        assert service is not None
        issue_id = notify_issue_id(reminder.subentry_id)
        if not self.hass.services.has_service("notify", service):
            # E.g. the phone was removed or renamed. Say so in Repairs rather
            # than failing with only a log entry.
            _LOGGER.warning(
                "%s: notify.%s does not exist, notification not sent",
                reminder.name,
                service,
            )
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=TRANSLATION_KEY_NOTIFY_MISSING,
                translation_placeholders={
                    "name": reminder.name,
                    "action": f"notify.{service}",
                },
            )
            return
        ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        data: dict[str, Any] = {"title": title, "message": message}
        if service.startswith(MOBILE_APP_PREFIX):
            actions = [
                {"action": notification_action(reminder.subentry_id), "title": "Mark done"}
            ]
            if ask:
                actions.append({"action": NOTIFICATION_ACTION_NOT_NOW, "title": "Not now"})
            data["data"] = {"tag": self._tag(reminder), "actions": actions}
        await self.hass.services.async_call("notify", service, data, blocking=False)

    async def _async_clear_notification(self, reminder: Reminder) -> None:
        service = reminder.notify_service
        if (
            service
            and service.startswith(MOBILE_APP_PREFIX)
            and self.hass.services.has_service("notify", service)
        ):
            await self.hass.services.async_call(
                "notify",
                service,
                {"message": "clear_notification", "data": {"tag": self._tag(reminder)}},
                blocking=False,
            )

    @staticmethod
    def _tag(reminder: Reminder) -> str:
        return f"custom_repairs_{reminder.subentry_id.lower()}"

    async def _async_notify_tick(self, subentry_id: str, _now: datetime | None = None) -> None:
        """Daily at the reminder's notify time: heads-up, due, and repeats."""
        reminder = self.reminders[subentry_id]
        today = dt_util.now().date()
        age = reminder.age(today)
        if reminder.warn and age == reminder.interval - reminder.warn:
            due = reminder.next_due()
            await self._async_notify(
                reminder,
                f"{reminder.name} due in {reminder.warn} day{'s' if reminder.warn != 1 else ''}",
                f"Heads up: {reminder.name.lower()} is due on {due.strftime('%b')} {due.day}.",
            )
            return
        repeat = int(
            reminder.subentry.data.get(CONF_NOTIFY_REPEAT_DAYS, DEFAULT_NOTIFY_REPEAT_DAYS)
        )
        if age >= reminder.interval and (age - reminder.interval) % repeat == 0:
            await self._async_notify(
                reminder,
                reminder.name,
                f"{reminder.status_text(today)} ({age} days since last done).",
            )

    async def _async_notification_action(self, event: Event) -> None:
        action = event.data.get("action")
        for sid in self.reminders:
            if action == notification_action(sid):
                await self.async_mark_done(sid, SOURCE_NOTIFICATION)
                return

    # ---- auto-resolve from a sensor --------------------------------------

    @callback
    def _async_done_entity_changed(
        self, subentry_id: str, event: Event[EventStateChangedData]
    ) -> None:
        reminder = self.reminders[subentry_id]
        data = reminder.subentry.data
        new, old = event.data["new_state"], event.data["old_state"]
        is_event_entity = event.data["entity_id"].startswith("event.")

        if (
            not is_event_entity
            and new is not None
            and old is not None
            and new.state == old.state
        ):
            # Only an attribute changed (signal strength, last seen): not an
            # activation, and it must not restart a running "hold for" timer.
            return
        if cancel := self._pending_done.pop(subentry_id, None):
            cancel()
        if new is None or new.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return
        if (
            old is None
            or old.state == STATE_UNAVAILABLE
            or (old.state == STATE_UNKNOWN and not is_event_entity)
        ):
            # First seen after a restart, reconnect or battery swap; not a
            # real activation.
            return
        if not is_event_entity and new.state != data.get(CONF_DONE_STATE, DEFAULT_DONE_STATE):
            return

        name = new.name
        hold = data.get(CONF_DONE_FOR) or {}
        seconds = timedelta(**hold).total_seconds() if hold else 0
        if seconds <= 0:
            self.hass.async_create_task(self._async_done_detected(subentry_id, name))
            return

        @callback
        def _held(_now: datetime) -> None:
            self._pending_done.pop(subentry_id, None)
            self.hass.async_create_task(self._async_done_detected(subentry_id, name))

        self._pending_done[subentry_id] = async_call_later(self.hass, seconds, _held)

    async def _async_done_detected(self, subentry_id: str, sensor_name: str) -> None:
        reminder = self.reminders[subentry_id]
        data = reminder.subentry.data
        today = dt_util.now().date()

        if data.get(CONF_DONE_ONLY_WHEN_DUE, True) and reminder.status(today) == STATUS_OK:
            _LOGGER.debug("%s: %s ignored, not due yet", reminder.name, sensor_name)
            return
        cooldown = timedelta(
            hours=float(data.get(CONF_DONE_COOLDOWN_HOURS, DEFAULT_DONE_COOLDOWN_HOURS))
        )
        if reminder.marked_at and dt_util.utcnow() - reminder.marked_at < cooldown:
            _LOGGER.debug("%s: %s ignored, marked done recently", reminder.name, sensor_name)
            return

        if data.get(CONF_DONE_MODE, DONE_MODE_ASK) == DONE_MODE_AUTO:
            await self.async_mark_done(subentry_id, SOURCE_SENSOR, source_name=sensor_name)
            return

        question = f"{sensor_name} was triggered. Was the {reminder.name.lower()} done?"
        if reminder.notify_service:
            await self._async_notify(reminder, f"{reminder.name}: done?", question, ask=True)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            confirm_issue_id(subentry_id),
            is_fixable=True,
            is_persistent=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key=TRANSLATION_KEY_REMINDER_CONFIRM,
            translation_placeholders={"name": reminder.name, "sensor": sensor_name},
            data={"subentry_id": subentry_id},
        )


type CustomRepairsConfigEntry = ConfigEntry[ReminderManager]


def get_manager(hass: HomeAssistant) -> ReminderManager | None:
    """Return the manager of the (single) loaded config entry."""
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    return None

