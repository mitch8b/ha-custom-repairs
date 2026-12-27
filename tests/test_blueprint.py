"""Run the maintenance reminder blueprint against a real automation engine."""

from __future__ import annotations

import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.custom_repairs.const import DOMAIN, EVENT_ISSUE_FIXED

BLUEPRINT = (
    Path(__file__).parent.parent
    / "blueprints/automation/custom_repairs/maintenance_reminder.yaml"
)
LAST_DONE = "input_datetime.filter_last_done"
BUTTON = "input_button.filter_replaced"
SENSOR = "input_boolean.filter_cover"
DONE_ACTION = "CUSTOM_REPAIRS_DONE_FILTER_LAST_DONE"
ISSUE_ID = "filter_last_done_due"
CONFIRM_ISSUE_ID = "filter_last_done_confirm"
TODAY = date(2026, 11, 14)

# The blueprint's daily time trigger keeps its next-day timer scheduled.
pytestmark = pytest.mark.parametrize("expected_lingering_timers", [True])


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    return


@pytest.fixture
async def notify_calls(hass: HomeAssistant) -> list[ServiceCall]:
    return async_mock_service(hass, "notify", "mobile_app_test_phone")


@pytest.fixture
async def phone(hass: HomeAssistant) -> str:
    entry = MockConfigEntry(domain="mobile_app")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("mobile_app", "test_phone")},
        name="Test Phone",
    )
    return device.id


async def _setup(
    hass: HomeAssistant,
    tmp_path: Path,
    freezer: FrozenDateTimeFactory,
    *,
    days_since: int,
    **inputs,
) -> None:
    """Set up helpers, Custom Repairs and one automation from the blueprint."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(f"{TODAY.isoformat()} 08:00:00+00:00")
    hass.config.config_dir = str(tmp_path)
    dest = tmp_path / "blueprints/automation/custom_repairs/maintenance_reminder.yaml"
    dest.parent.mkdir(parents=True)
    shutil.copy(BLUEPRINT, dest)

    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert await async_setup_component(
        hass, "input_datetime", {"input_datetime": {"filter_last_done": {"has_date": True}}}
    )
    assert await async_setup_component(
        hass, "input_button", {"input_button": {"filter_replaced": {}}}
    )
    assert await async_setup_component(
        hass, "input_boolean", {"input_boolean": {"filter_cover": {}}}
    )
    await hass.services.async_call(
        "input_datetime",
        "set_datetime",
        {"entity_id": LAST_DONE, "date": (TODAY - timedelta(days=days_since)).isoformat()},
        blocking=True,
    )
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "id": "reminder",
                "alias": "Filter reminder",
                "use_blueprint": {
                    "path": "custom_repairs/maintenance_reminder.yaml",
                    "input": {
                        "reminder_name": "Filter",
                        "last_done": LAST_DONE,
                        "interval_days": 90,
                        "warn_days_before": 7,
                        "repeat_every_days": 2,
                        "done_button": [BUTTON],
                        "done_entity": [SENSOR],
                        **inputs,
                    },
                },
            }
        },
    )
    await hass.async_block_till_done()
    assert hass.states.get("automation.filter_reminder").state == "on"


async def _run_daily_check(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(f"{TODAY.isoformat()} 09:00:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


def _issue(hass: HomeAssistant, issue_id: str = ISSUE_ID) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, issue_id)


async def test_due_day_creates_issue_and_notifies(
    hass, tmp_path, freezer, phone, notify_calls
) -> None:
    await _setup(hass, tmp_path, freezer, days_since=90, notify_device=phone)
    await _run_daily_check(hass, freezer)

    issue = _issue(hass)
    assert issue is not None and issue.is_fixable
    assert "Filter is due today" in issue.translation_placeholders["description"]
    assert len(notify_calls) == 1
    data = notify_calls[0].data
    assert data["message"].startswith("Filter is due today")
    assert data["data"]["actions"][0]["action"] == DONE_ACTION


async def test_overdue_repeats_every_n_days_and_refreshes_issue_daily(
    hass, tmp_path, freezer, phone, notify_calls
) -> None:
    # 93 days: 3 days overdue, not a repeat day (every 2) -> no notification,
    # but the Repairs text is refreshed.
    await _setup(hass, tmp_path, freezer, days_since=93, notify_device=phone)
    await _run_daily_check(hass, freezer)

    assert "3 days overdue" in _issue(hass).translation_placeholders["description"]
    assert notify_calls == []


async def test_heads_up_before_due(hass, tmp_path, freezer, phone, notify_calls) -> None:
    await _setup(hass, tmp_path, freezer, days_since=83, notify_device=phone)
    await _run_daily_check(hass, freezer)

    assert _issue(hass) is None
    assert len(notify_calls) == 1
    assert notify_calls[0].data["title"] == "Filter due in 7 days"


async def test_no_phone_still_creates_issue(hass, tmp_path, freezer, notify_calls) -> None:
    await _setup(hass, tmp_path, freezer, days_since=95)
    await _run_daily_check(hass, freezer)

    assert _issue(hass) is not None
    assert notify_calls == []


async def test_button_marks_done(hass, tmp_path, freezer, phone, notify_calls) -> None:
    await _setup(hass, tmp_path, freezer, days_since=92, notify_device=phone)
    await _run_daily_check(hass, freezer)
    assert _issue(hass) is not None

    await hass.services.async_call(
        "input_button", "press", {"entity_id": BUTTON}, blocking=True
    )
    await hass.async_block_till_done()

    assert hass.states.get(LAST_DONE).state == TODAY.isoformat()
    assert _issue(hass) is None
    assert notify_calls[-1].data["message"] == "clear_notification"


async def test_notification_action_marks_done(
    hass, tmp_path, freezer, phone, notify_calls
) -> None:
    await _setup(hass, tmp_path, freezer, days_since=92, notify_device=phone)

    hass.bus.async_fire("mobile_app_notification_action", {"action": "SOMETHING_ELSE"})
    await hass.async_block_till_done()
    assert hass.states.get(LAST_DONE).state != TODAY.isoformat()

    hass.bus.async_fire("mobile_app_notification_action", {"action": DONE_ACTION})
    await hass.async_block_till_done()
    assert hass.states.get(LAST_DONE).state == TODAY.isoformat()


async def test_unrelated_events_do_not_start_a_run(hass, tmp_path, freezer, notify_calls) -> None:
    """Other reminders' events must not fill this automation's traces."""
    await _setup(hass, tmp_path, freezer, days_since=92)

    def last_triggered():
        return hass.states.get("automation.filter_reminder").attributes["last_triggered"]

    hass.bus.async_fire("mobile_app_notification_action", {"action": "SOMETHING_ELSE"})
    hass.bus.async_fire(EVENT_ISSUE_FIXED, {"issue_id": "unrelated"})
    await hass.async_block_till_done()
    assert last_triggered() is None

    hass.bus.async_fire(EVENT_ISSUE_FIXED, {"issue_id": CONFIRM_ISSUE_ID})
    await hass.async_block_till_done()
    assert last_triggered() is not None
    assert hass.states.get(LAST_DONE).state == TODAY.isoformat()


async def test_repairs_submit_marks_done(hass, tmp_path, freezer, notify_calls) -> None:
    await _setup(hass, tmp_path, freezer, days_since=92)
    await _run_daily_check(hass, freezer)

    # The fix flow fires this event (covered in test_init); other issues are ignored.
    hass.bus.async_fire(EVENT_ISSUE_FIXED, {"issue_id": "unrelated"})
    await hass.async_block_till_done()
    assert hass.states.get(LAST_DONE).state != TODAY.isoformat()

    hass.bus.async_fire(EVENT_ISSUE_FIXED, {"issue_id": ISSUE_ID})
    await hass.async_block_till_done()
    assert hass.states.get(LAST_DONE).state == TODAY.isoformat()
    assert _issue(hass) is None


async def test_sensor_ask_sends_notification(
    hass, tmp_path, freezer, phone, notify_calls
) -> None:
    await _setup(hass, tmp_path, freezer, days_since=88, notify_device=phone)

    hass.states.async_set(SENSOR, "on")
    await hass.async_block_till_done()

    assert hass.states.get(LAST_DONE).state != TODAY.isoformat()
    assert notify_calls[-1].data["title"] == "Filter: done?"
    actions = [a["action"] for a in notify_calls[-1].data["data"]["actions"]]
    assert actions == [DONE_ACTION, "CUSTOM_REPAIRS_NOT_NOW"]


async def test_sensor_ask_without_phone_creates_confirm_issue(
    hass, tmp_path, freezer, notify_calls
) -> None:
    await _setup(hass, tmp_path, freezer, days_since=95)

    hass.states.async_set(SENSOR, "on")
    await hass.async_block_till_done()
    assert _issue(hass, CONFIRM_ISSUE_ID) is not None

    hass.bus.async_fire(EVENT_ISSUE_FIXED, {"issue_id": CONFIRM_ISSUE_ID})
    await hass.async_block_till_done()
    assert hass.states.get(LAST_DONE).state == TODAY.isoformat()
    assert _issue(hass, CONFIRM_ISSUE_ID) is None


async def test_sensor_auto_marks_done(hass, tmp_path, freezer, notify_calls) -> None:
    await _setup(hass, tmp_path, freezer, days_since=95, done_mode="auto")

    hass.states.async_set(SENSOR, "on")
    await hass.async_block_till_done()
    assert hass.states.get(LAST_DONE).state == TODAY.isoformat()


async def test_sensor_ignored_when_not_due(hass, tmp_path, freezer, notify_calls) -> None:
    await _setup(hass, tmp_path, freezer, days_since=30, done_mode="auto")

    hass.states.async_set(SENSOR, "on")
    await hass.async_block_till_done()
    assert hass.states.get(LAST_DONE).state != TODAY.isoformat()


async def test_sensor_ignored_after_unavailable(
    hass, tmp_path, freezer, notify_calls
) -> None:
    await _setup(hass, tmp_path, freezer, days_since=95, done_mode="auto")

    hass.states.async_set(SENSOR, "unavailable")
    await hass.async_block_till_done()
    hass.states.async_set(SENSOR, "on")
    await hass.async_block_till_done()
    assert hass.states.get(LAST_DONE).state != TODAY.isoformat()


async def test_sensor_when_not_due_allowed_if_guard_off(
    hass, tmp_path, freezer, notify_calls
) -> None:
    await _setup(
        hass,
        tmp_path,
        freezer,
        days_since=30,
        done_mode="auto",
        done_only_when_due=False,
    )

    hass.states.async_set(SENSOR, "on")
    await hass.async_block_till_done()
    assert hass.states.get(LAST_DONE).state == TODAY.isoformat()
