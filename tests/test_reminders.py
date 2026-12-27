"""Tests for built-in reminders (config subentries)."""

from __future__ import annotations

from datetime import date, timedelta
from http import HTTPStatus
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.repairs import DOMAIN as REPAIRS_DOMAIN
from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.custom_repairs.const import (
    DOMAIN,
    EVENT_ISSUE_FIXED,
    EVENT_REMINDER_DONE,
    SUBENTRY_TYPE_REMINDER,
)
from custom_components.custom_repairs.reminder import (
    STORAGE_KEY,
    confirm_issue_id,
    due_issue_id,
    notification_action,
    notify_issue_id,
)

TODAY = date(2026, 11, 14)
AGE = "sensor.furnace_filter_age"
NEXT_DUE = "sensor.furnace_filter_next_due"
STATUS = "sensor.furnace_filter_status"
LAST_DONE = "date.furnace_filter_last_done"
BUTTON = "button.furnace_filter_mark_done"
COVER = "input_boolean.filter_cover"
PHONE = "notify.mobile_app_test_phone"

# Daily midnight/notify-time listeners stay scheduled.
pytestmark = pytest.mark.parametrize("expected_lingering_timers", [True])


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    return


@pytest.fixture
async def entry(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> MockConfigEntry:
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(f"{TODAY.isoformat()} 08:00:00+00:00")
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"filter_cover": {}}})
    entry = MockConfigEntry(domain=DOMAIN, title="Custom Repairs")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
def notify_calls(hass: HomeAssistant) -> list[ServiceCall]:
    return async_mock_service(hass, "notify", "mobile_app_test_phone")


def _form(
    *,
    name: str = "Furnace filter",
    days_ago: int | None = 87,
    notify: str = "none",
    done: dict[str, Any] | None = None,
    **main: Any,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "name": name,
        "interval_days": 90,
        "warn_days_before": 7,
        "severity": "warning",
        "notifications": {
            "notify": notify,
            "notify_time": "09:00:00",
            "notify_repeat_days": 2,
        },
        "auto_done": {
            "done_state": "on",
            "done_mode": "ask",
            "done_only_when_due": True,
            "done_cooldown_hours": 12,
            **(done or {}),
        },
        **main,
    }
    if days_ago is not None:
        data["initial_last_done"] = (TODAY - timedelta(days=days_ago)).isoformat()
    return data


async def _add(hass: HomeAssistant, entry: MockConfigEntry, **kwargs: Any) -> str:
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_REMINDER), context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], _form(**kwargs)
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return next(reversed(entry.subentries))


async def _next_day(hass: HomeAssistant, freezer: FrozenDateTimeFactory, at: str = "00:00:01") -> None:
    now = dt_util.now()
    freezer.move_to(f"{(now.date() + timedelta(days=1)).isoformat()} {at}+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def _at(hass: HomeAssistant, freezer: FrozenDateTimeFactory, when: str) -> None:
    freezer.move_to(f"{dt_util.now().date().isoformat()} {when}+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


def _state(hass: HomeAssistant, entity_id: str) -> str:
    return hass.states.get(entity_id).state


def _issue(hass: HomeAssistant, issue_id: str) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, issue_id)


# ---- setup and entities -------------------------------------------------


async def test_add_reminder_creates_entities(hass, entry) -> None:
    sid = await _add(hass, entry)

    assert entry.subentries[sid].title == "Furnace filter"
    assert _state(hass, AGE) == "87"
    assert _state(hass, NEXT_DUE) == "2026-11-17"
    assert _state(hass, STATUS) == "due_soon"
    assert _state(hass, LAST_DONE) == "2026-08-19"
    assert hass.states.get(BUTTON) is not None

    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, sid), entry.entry_id)
    assert device is not None and device.name == "Furnace filter"
    assert er.async_get(hass).async_get(AGE).device_id == device.id


async def test_link_to_existing_device(hass, entry) -> None:
    other = MockConfigEntry(domain="test")
    other.add_to_hass(hass)
    thermostat = dr.async_get(hass).async_get_or_create(
        config_entry_id=other.entry_id, identifiers={("test", "t1")}, name="Thermostat"
    )
    sid = await _add(hass, entry, device_id=thermostat.id)

    ent_reg = er.async_get(hass)
    entries = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    assert {e.device_id for e in entries} == {thermostat.id}
    assert hass.states.get("sensor.thermostat_furnace_filter_age").state == "87"
    assert dr.async_get(hass).async_get_device_by_identifier((DOMAIN, sid), entry.entry_id) is None


async def test_switch_to_existing_device_removes_own_device(hass, entry) -> None:
    sid = await _add(hass, entry)
    dev_reg = dr.async_get(hass)
    assert dev_reg.async_get_device_by_identifier((DOMAIN, sid), entry.entry_id)

    other = MockConfigEntry(domain="test")
    other.add_to_hass(hass)
    thermostat = dev_reg.async_get_or_create(
        config_entry_id=other.entry_id, identifiers={("test", "t1")}, name="Thermostat"
    )
    result = await entry.start_subentry_reconfigure_flow(hass, sid)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], _form(days_ago=None, device_id=thermostat.id)
    )
    assert result["type"] is FlowResultType.ABORT
    await hass.async_block_till_done()

    # Same entities (and entity IDs), now on the thermostat; no leftover device.
    assert er.async_get(hass).async_get(AGE).device_id == thermostat.id
    assert _state(hass, AGE) == "87"
    assert dev_reg.async_get_device_by_identifier((DOMAIN, sid), entry.entry_id) is None
    assert dev_reg.async_get(thermostat.id) is not None


@pytest.mark.parametrize(
    ("changes", "errors"),
    [
        ({"warn_days_before": 90}, {"warn_days_before": "warn_not_before_interval"}),
        ({"name": "  "}, {"name": "name_required"}),
    ],
)
async def test_flow_rejects_invalid_input(hass, entry, changes, errors) -> None:
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_REMINDER), context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], _form() | changes
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == errors
    assert not entry.subentries

    # Correcting the input creates the reminder.
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], _form())
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_reconfigure_rejects_invalid_input(hass, entry) -> None:
    sid = await _add(hass, entry)
    result = await entry.start_subentry_reconfigure_flow(hass, sid)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], _form(days_ago=None, warn_days_before=120)
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"warn_days_before": "warn_not_before_interval"}
    assert entry.subentries[sid].data["warn_days_before"] == 7


async def test_defaults_last_done_to_today(hass, entry) -> None:
    await _add(hass, entry, days_ago=None)
    assert _state(hass, LAST_DONE) == TODAY.isoformat()
    assert _state(hass, STATUS) == "ok"


async def test_flow_lists_notify_actions(hass, entry, notify_calls) -> None:
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_REMINDER), context={"source": SOURCE_USER}
    )
    schema = result["data_schema"].schema
    notify_section = next(v for k, v in schema.items() if str(k) == "notifications")
    notify_field = next(v for k, v in notify_section.schema.schema.items() if str(k) == "notify")
    assert notify_field.config["options"] == ["none", PHONE]


# ---- status and Repairs ---------------------------------------------------


async def test_becomes_overdue_and_issue_tracks_days(hass, entry, freezer) -> None:
    sid = await _add(hass, entry, days_ago=89)
    assert _issue(hass, due_issue_id(sid)) is None

    await _next_day(hass, freezer)
    assert _state(hass, STATUS) == "overdue"
    issue = _issue(hass, due_issue_id(sid))
    assert issue.is_fixable and issue.translation_key == "reminder_due"
    assert issue.translation_placeholders["status"] == "Furnace filter is due today"

    await _next_day(hass, freezer)
    assert _state(hass, AGE) == "91"
    assert (
        _issue(hass, due_issue_id(sid)).translation_placeholders["status"]
        == "Furnace filter is 1 day overdue"
    )


async def test_button_marks_done(hass, entry) -> None:
    sid = await _add(hass, entry, days_ago=95)
    events = async_capture_events(hass, EVENT_REMINDER_DONE)
    assert _issue(hass, due_issue_id(sid)) is not None

    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await hass.async_block_till_done()

    assert _state(hass, LAST_DONE) == TODAY.isoformat()
    assert _state(hass, STATUS) == "ok"
    assert _issue(hass, due_issue_id(sid)) is None
    assert events[0].data["source"] == "button"
    assert events[0].data["name"] == "Furnace filter"


async def test_edit_last_done_date(hass, entry) -> None:
    await _add(hass, entry, days_ago=95)
    await hass.services.async_call(
        "date", "set_value", {"entity_id": LAST_DONE, "date": "2026-11-01"}, blocking=True
    )
    await hass.async_block_till_done()
    assert _state(hass, AGE) == "13"


async def test_mark_done_action_with_date(hass, entry) -> None:
    await _add(hass, entry, days_ago=95)
    await hass.services.async_call(
        DOMAIN, "mark_done", {"entity_id": BUTTON, "date": "2026-11-10"}, blocking=True
    )
    await hass.async_block_till_done()
    assert _state(hass, LAST_DONE) == "2026-11-10"


async def test_future_date_rejected(hass, entry) -> None:
    await _add(hass, entry, days_ago=95)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "mark_done", {"entity_id": BUTTON, "date": "2026-11-15"}, blocking=True
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "date", "set_value", {"entity_id": LAST_DONE, "date": "2027-01-01"}, blocking=True
        )
    assert _state(hass, AGE) == "95"


async def test_repairs_submit_marks_done(hass, entry, hass_client) -> None:
    assert await async_setup_component(hass, REPAIRS_DOMAIN, {})
    sid = await _add(hass, entry, days_ago=95)
    fixed = async_capture_events(hass, EVENT_ISSUE_FIXED)

    client = await hass_client()
    resp = await client.post(
        "/api/repairs/issues/fix", json={"handler": DOMAIN, "issue_id": due_issue_id(sid)}
    )
    assert resp.status == HTTPStatus.OK
    flow = await resp.json()
    assert flow["description_placeholders"]["name"] == "Furnace filter"
    resp = await client.post(f"/api/repairs/issues/fix/{flow['flow_id']}")
    assert (await resp.json())["type"] == "create_entry"
    await hass.async_block_till_done()

    assert _state(hass, LAST_DONE) == TODAY.isoformat()
    assert _issue(hass, due_issue_id(sid)) is None
    assert fixed[0].data == {"issue_id": due_issue_id(sid)}


async def test_state_survives_reload(hass, entry) -> None:
    await _add(hass, entry, days_ago=95)
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await hass.async_block_till_done()

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, LAST_DONE) == TODAY.isoformat()


async def test_reconfigure_keeps_last_done(hass, entry) -> None:
    sid = await _add(hass, entry, days_ago=87)
    result = await entry.start_subentry_reconfigure_flow(hass, sid)
    assert result["step_id"] == "reconfigure"
    form = _form(name="Furnace filter", days_ago=None)
    form["interval_days"] = 30
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], form)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()

    assert _state(hass, LAST_DONE) == "2026-08-19"
    assert _state(hass, STATUS) == "overdue"
    assert _issue(hass, due_issue_id(sid)) is not None


async def test_remove_reminder_cleans_up(hass, entry) -> None:
    sid = await _add(hass, entry, days_ago=95)
    assert _issue(hass, due_issue_id(sid)) is not None

    assert hass.config_entries.async_remove_subentry(entry, sid)
    await hass.async_block_till_done()

    assert hass.states.get(AGE) is None
    assert er.async_get(hass).async_get(AGE) is None
    assert _issue(hass, due_issue_id(sid)) is None


async def test_unload(hass, entry) -> None:
    await _add(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)


# ---- notifications ------------------------------------------------------


async def test_notifications_schedule(hass, entry, freezer, notify_calls) -> None:
    await _add(hass, entry, days_ago=82, notify=PHONE)

    await _next_day(hass, freezer)  # 83 days: heads-up day
    await _at(hass, freezer, "09:00:00")
    assert notify_calls[-1].data["title"] == "Furnace filter due in 7 days"
    assert notify_calls[-1].data["message"] == "Heads up: furnace filter is due on Nov 22."
    count = len(notify_calls)

    for _ in range(6):  # 84..89: nothing
        await _next_day(hass, freezer)
        await _at(hass, freezer, "09:00:00")
    assert len(notify_calls) == count

    await _next_day(hass, freezer)  # 90: due
    await _at(hass, freezer, "09:00:00")
    assert notify_calls[-1].data["message"].startswith("Furnace filter is due today")
    assert notify_calls[-1].data["data"]["actions"][0]["title"] == "Mark done"

    await _next_day(hass, freezer)  # 91: not a repeat day
    await _at(hass, freezer, "09:00:00")
    assert len(notify_calls) == count + 1

    await _next_day(hass, freezer)  # 92: repeat
    await _at(hass, freezer, "09:00:00")
    assert notify_calls[-1].data["message"].startswith("Furnace filter is 2 days overdue")


async def test_non_mobile_app_notifier_gets_no_actions(hass, entry, freezer) -> None:
    calls = async_mock_service(hass, "notify", "family_email")
    await _add(hass, entry, days_ago=89, notify="notify.family_email")
    await _next_day(hass, freezer)
    await _at(hass, freezer, "09:00:00")
    assert "data" not in calls[-1].data


async def test_missing_notify_action_raises_repair(hass, entry, freezer) -> None:
    sid = await _add(hass, entry, days_ago=89, notify="notify.mobile_app_gone")
    await _next_day(hass, freezer)  # 90: due
    await _at(hass, freezer, "09:00:00")
    issue = _issue(hass, notify_issue_id(sid))
    assert issue is not None and not issue.is_fixable
    assert issue.translation_placeholders == {
        "name": "Furnace filter",
        "action": "notify.mobile_app_gone",
    }

    # Marking done doesn't try to clear a notification on the missing phone.
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    assert _state(hass, STATUS) == "ok"

    # Once the action exists again, the next notification clears the item.
    calls = async_mock_service(hass, "notify", "mobile_app_gone")
    await hass.services.async_call(
        "date", "set_value", {"entity_id": LAST_DONE, "date": "2026-08-17"}, blocking=True
    )
    await _next_day(hass, freezer)  # 91 days since 2026-08-17: not a repeat day
    await _next_day(hass, freezer)  # 92: repeat
    await _at(hass, freezer, "09:00:00")
    assert calls[-1].data["message"].startswith("Furnace filter is 2 days overdue")
    assert _issue(hass, notify_issue_id(sid)) is None


async def test_notification_action_marks_done(hass, entry, notify_calls) -> None:
    sid = await _add(hass, entry, days_ago=95, notify=PHONE)

    hass.bus.async_fire("mobile_app_notification_action", {"action": "OTHER"})
    await hass.async_block_till_done()
    assert _state(hass, LAST_DONE) != TODAY.isoformat()

    hass.bus.async_fire("mobile_app_notification_action", {"action": notification_action(sid)})
    await hass.async_block_till_done()
    assert _state(hass, LAST_DONE) == TODAY.isoformat()
    assert notify_calls[-1].data["message"] == "clear_notification"


# ---- mark done from a sensor ---------------------------------------------


async def _trigger(hass: HomeAssistant, state: str = "on") -> None:
    hass.states.async_set(COVER, "off")
    await hass.async_block_till_done()
    hass.states.async_set(COVER, state)
    await hass.async_block_till_done()


async def test_sensor_auto(hass, entry) -> None:
    events = async_capture_events(hass, EVENT_REMINDER_DONE)
    await _add(hass, entry, days_ago=95, done={"done_entity": COVER, "done_mode": "auto"})
    await _trigger(hass)
    assert _state(hass, LAST_DONE) == TODAY.isoformat()
    assert events[0].data["source"] == "sensor"
    assert events[0].data["source_name"] == "filter cover"


async def test_sensor_wrong_state_ignored(hass, entry) -> None:
    await _add(hass, entry, days_ago=95, done={"done_entity": COVER, "done_mode": "auto"})
    hass.states.async_set(COVER, "on")
    await hass.async_block_till_done()
    hass.states.async_set(COVER, "off")
    await hass.async_block_till_done()
    assert _state(hass, LAST_DONE) == TODAY.isoformat()  # the "on" counted

    # Fresh reminder: only "off" transitions -> nothing.
    await hass.services.async_call(
        "date", "set_value", {"entity_id": LAST_DONE, "date": "2026-08-01"}, blocking=True
    )
    hass.states.async_set(COVER, "off", {"x": 1})
    await hass.async_block_till_done()
    assert _state(hass, LAST_DONE) == "2026-08-01"


async def test_sensor_ask_with_notify(hass, entry, notify_calls) -> None:
    await _add(hass, entry, days_ago=95, notify=PHONE, done={"done_entity": COVER})
    await _trigger(hass)
    assert _state(hass, LAST_DONE) != TODAY.isoformat()
    assert notify_calls[-1].data["title"] == "Furnace filter: done?"
    assert [a["title"] for a in notify_calls[-1].data["data"]["actions"]] == ["Mark done", "Not now"]


async def test_sensor_ask_without_notify_creates_confirm_issue(hass, entry, hass_client) -> None:
    assert await async_setup_component(hass, REPAIRS_DOMAIN, {})
    sid = await _add(hass, entry, days_ago=95, done={"done_entity": COVER})
    await _trigger(hass)
    issue = _issue(hass, confirm_issue_id(sid))
    assert issue is not None and issue.translation_key == "reminder_confirm"

    client = await hass_client()
    resp = await client.post(
        "/api/repairs/issues/fix", json={"handler": DOMAIN, "issue_id": confirm_issue_id(sid)}
    )
    flow = await resp.json()
    await client.post(f"/api/repairs/issues/fix/{flow['flow_id']}")
    await hass.async_block_till_done()
    assert _state(hass, LAST_DONE) == TODAY.isoformat()
    assert _issue(hass, confirm_issue_id(sid)) is None


async def test_sensor_ignored_when_not_due(hass, entry) -> None:
    await _add(hass, entry, days_ago=30, done={"done_entity": COVER, "done_mode": "auto"})
    await _trigger(hass)
    assert _state(hass, AGE) == "30"


async def test_sensor_not_due_allowed_when_guard_off(hass, entry) -> None:
    await _add(
        hass,
        entry,
        days_ago=30,
        done={"done_entity": COVER, "done_mode": "auto", "done_only_when_due": False},
    )
    await _trigger(hass)
    assert _state(hass, AGE) == "0"


async def test_sensor_cooldown(hass, entry, freezer) -> None:
    await _add(hass, entry, days_ago=95, done={"done_entity": COVER, "done_mode": "auto", "done_only_when_due": False})
    await _trigger(hass)
    assert _state(hass, AGE) == "0"
    await hass.services.async_call(
        "date", "set_value", {"entity_id": LAST_DONE, "date": "2026-08-01"}, blocking=True
    )
    # Setting the date counts as marking it; within the cooldown the sensor is ignored.
    await _trigger(hass)
    assert _state(hass, LAST_DONE) == "2026-08-01"

    freezer.tick(timedelta(hours=13))
    await _trigger(hass)
    assert _state(hass, LAST_DONE) == TODAY.isoformat()


async def test_sensor_from_unavailable_ignored(hass, entry) -> None:
    await _add(hass, entry, days_ago=95, done={"done_entity": COVER, "done_mode": "auto"})
    hass.states.async_set(COVER, "unavailable")
    await hass.async_block_till_done()
    hass.states.async_set(COVER, "on")
    await hass.async_block_till_done()
    assert _state(hass, AGE) == "95"


async def test_sensor_must_hold(hass, entry, freezer) -> None:
    await _add(
        hass,
        entry,
        days_ago=95,
        done={"done_entity": COVER, "done_mode": "auto", "done_for": {"seconds": 30}},
    )
    await _trigger(hass)
    freezer.tick(timedelta(seconds=10))
    hass.states.async_set(COVER, "off")
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert _state(hass, AGE) == "95"

    hass.states.async_set(COVER, "on")
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert _state(hass, AGE) == "0"


async def test_sensor_attribute_update_keeps_hold_timer(hass, entry, freezer) -> None:
    await _add(
        hass,
        entry,
        days_ago=95,
        done={"done_entity": COVER, "done_mode": "auto", "done_for": {"seconds": 30}},
    )
    await _trigger(hass)
    freezer.tick(timedelta(seconds=20))
    hass.states.async_set(COVER, "on", {"linkquality": 80})  # still on
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert _state(hass, AGE) == "0"


async def test_sensor_attribute_update_is_not_an_activation(hass, entry) -> None:
    await _add(
        hass,
        entry,
        days_ago=95,
        done={"done_entity": COVER, "done_mode": "auto", "done_cooldown_hours": 0},
    )
    await _trigger(hass)
    await hass.services.async_call(
        "date", "set_value", {"entity_id": LAST_DONE, "date": "2026-08-01"}, blocking=True
    )
    hass.states.async_set(COVER, "on", {"linkquality": 80})  # still on
    await hass.async_block_till_done()
    assert _state(hass, LAST_DONE) == "2026-08-01"


@pytest.mark.parametrize(
    ("entity_id", "state"),
    [("binary_sensor.cover", "on"), ("event.cover_button", "2026-11-14T07:00:00+00:00")],
)
async def test_sensor_first_seen_state_ignored(hass, entry, entity_id, state) -> None:
    """A sensor that shows up already active (restart) is not an activation."""
    await _add(hass, entry, days_ago=95, done={"done_entity": entity_id, "done_mode": "auto"})
    hass.states.async_set(entity_id, state)
    await hass.async_block_till_done()
    assert _state(hass, AGE) == "95"


async def test_event_entity_any_event_counts(hass, entry) -> None:
    await _add(hass, entry, days_ago=95, done={"done_entity": "event.cover_button", "done_mode": "auto"})
    hass.states.async_set("event.cover_button", "unknown")
    await hass.async_block_till_done()
    hass.states.async_set("event.cover_button", "2026-11-14T08:00:00+00:00")
    await hass.async_block_till_done()
    assert _state(hass, AGE) == "0"


# ---- housekeeping -------------------------------------------------------


async def test_orphan_issues_removed_on_setup(hass, freezer) -> None:
    await hass.config.async_set_time_zone("UTC")
    ir.async_create_issue(
        hass, DOMAIN, "reminder_gone", is_fixable=False, severity=ir.IssueSeverity.WARNING,
        translation_key="reminder_due",
    )
    ir.async_create_issue(
        hass, DOMAIN, "user_issue", is_fixable=False, severity=ir.IssueSeverity.WARNING,
        translation_key="issue",
    )
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert _issue(hass, "reminder_gone") is None
    assert _issue(hass, "user_issue") is not None


async def test_remove_entry_cleans_up(hass, entry, hass_storage) -> None:
    sid = await _add(hass, entry, days_ago=95)
    await hass.services.async_call(
        DOMAIN,
        "create_issue",
        {"issue_id": "mine", "title": "t", "description": "d"},
        blocking=True,
    )
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await hass.services.async_call(
        "date", "set_value", {"entity_id": LAST_DONE, "date": "2026-08-01"}, blocking=True
    )
    assert _issue(hass, due_issue_id(sid)) is not None
    assert STORAGE_KEY in hass_storage

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()

    assert not [key for key in ir.async_get(hass).issues if key[0] == DOMAIN]
    assert STORAGE_KEY not in hass_storage


async def test_diagnostics(hass, entry) -> None:
    from custom_components.custom_repairs.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    sid = await _add(hass, entry, notify="notify.mobile_app_someones_phone")
    result = await async_get_config_entry_diagnostics(hass, entry)
    (reminder,) = result["reminders"]
    assert reminder["subentry_id"] == sid
    assert reminder["name"] == "Furnace filter"
    assert reminder["last_done"] == "2026-08-19"
    assert reminder["next_due"] == "2026-11-17"
    assert reminder["status"] == "due_soon"
    assert reminder["marked_at"] is None
    assert reminder["settings"]["interval_days"] == 90
    assert reminder["settings"]["notify"] == "**REDACTED**"


async def test_logbook_descriptions(hass) -> None:
    from custom_components.custom_repairs.logbook import async_describe_events

    described = {}
    async_describe_events(hass, lambda d, e, fn: described.setdefault(e, fn))
    fn = described[EVENT_REMINDER_DONE]

    class Ev:
        def __init__(self, data):
            self.data = data

    assert fn(Ev({"name": "Filter", "last_done": "2026-11-14", "source": "button"}))[
        "message"
    ] == "marked done for 2026-11-14 with the Mark done button"
    assert fn(
        Ev({"name": "Filter", "last_done": "2026-11-14", "source": "sensor", "source_name": "Cover"})
    )["message"] == "marked done for 2026-11-14 automatically (Cover was triggered)"
