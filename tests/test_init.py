"""Tests for Custom Repairs."""

from http import HTTPStatus

import pytest
from homeassistant.components.repairs import DOMAIN as REPAIRS_DOMAIN
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
)

from custom_components.custom_repairs.const import DOMAIN, EVENT_ISSUE_FIXED


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load integrations from custom_components."""
    return


@pytest.fixture
async def setup_integration(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="Custom Repairs")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_config_flow(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY

    # single_config_entry: a second attempt aborts
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_create_update_delete(hass: HomeAssistant, setup_integration) -> None:
    registry = ir.async_get(hass)

    await hass.services.async_call(
        DOMAIN,
        "create_issue",
        {"issue_id": "furnace_filter_overdue", "title": "Filter", "description": "Day 90"},
        blocking=True,
    )
    issue = registry.async_get_issue(DOMAIN, "furnace_filter_overdue")
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.WARNING
    assert issue.is_fixable is False
    assert issue.is_persistent is True
    assert issue.translation_key == "issue"
    assert issue.translation_placeholders == {"title": "Filter", "description": "Day 90"}

    # Same issue_id updates in place
    await hass.services.async_call(
        DOMAIN,
        "create_issue",
        {
            "issue_id": "furnace_filter_overdue",
            "title": "Filter",
            "description": "Day 92",
            "severity": "error",
        },
        blocking=True,
    )
    issue = registry.async_get_issue(DOMAIN, "furnace_filter_overdue")
    assert issue.severity is ir.IssueSeverity.ERROR
    assert issue.translation_placeholders["description"] == "Day 92"

    await hass.services.async_call(
        DOMAIN, "delete_issue", {"issue_id": "furnace_filter_overdue"}, blocking=True
    )
    assert registry.async_get_issue(DOMAIN, "furnace_filter_overdue") is None

    # Deleting an unknown issue is a no-op
    await hass.services.async_call(
        DOMAIN, "delete_issue", {"issue_id": "nope"}, blocking=True
    )


async def test_invalid_input_rejected(hass: HomeAssistant, setup_integration) -> None:
    import voluptuous as vol

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "create_issue",
            {"issue_id": "Bad ID!", "title": "t", "description": "d"},
            blocking=True,
        )
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "create_issue",
            {"issue_id": "ok", "title": "t", "description": "d", "severity": "meh"},
            blocking=True,
        )


async def test_length_limits(hass: HomeAssistant, setup_integration) -> None:
    import voluptuous as vol

    for bad in (
        {"issue_id": "a" * 65, "title": "t", "description": "d"},
        {"issue_id": "ok", "title": "t" * 256, "description": "d"},
        {"issue_id": "ok", "title": "t", "description": "d" * 4097},
        {"issue_id": "ok", "title": "", "description": "d"},
    ):
        with pytest.raises(vol.Invalid):
            await hass.services.async_call(DOMAIN, "create_issue", bad, blocking=True)


async def test_learn_more_url_must_be_http(hass: HomeAssistant, setup_integration) -> None:
    import voluptuous as vol

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "create_issue",
            {
                "issue_id": "ok",
                "title": "t",
                "description": "d",
                "learn_more_url": "javascript:alert(1)",
            },
            blocking=True,
        )
    await hass.services.async_call(
        DOMAIN,
        "create_issue",
        {
            "issue_id": "ok",
            "title": "t",
            "description": "d",
            "learn_more_url": "https://example.com/filter",
        },
        blocking=True,
    )
    assert (
        ir.async_get(hass).async_get_issue(DOMAIN, "ok").learn_more_url
        == "https://example.com/filter"
    )


@pytest.mark.parametrize("service", ["create_issue", "delete_issue"])
async def test_non_admin_user_rejected(
    hass: HomeAssistant, hass_read_only_user, setup_integration, service
) -> None:
    from homeassistant.core import Context
    from homeassistant.exceptions import Unauthorized

    data = {"issue_id": "ok"}
    if service == "create_issue":
        data |= {"title": "t", "description": "d"}
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            service,
            data,
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )


async def test_admin_user_allowed(
    hass: HomeAssistant, hass_admin_user, setup_integration
) -> None:
    from homeassistant.core import Context

    await hass.services.async_call(
        DOMAIN,
        "create_issue",
        {"issue_id": "ok", "title": "t", "description": "d"},
        blocking=True,
        context=Context(user_id=hass_admin_user.id),
    )
    assert ir.async_get(hass).async_get_issue(DOMAIN, "ok") is not None


async def test_unload_entry(hass: HomeAssistant, setup_integration) -> None:
    from homeassistant.config_entries import ConfigEntryState

    assert await hass.config_entries.async_unload(setup_integration.entry_id)
    assert setup_integration.state is ConfigEntryState.NOT_LOADED


async def test_fix_flow_fires_event_and_removes_issue(
    hass: HomeAssistant, hass_client, setup_integration
) -> None:
    assert await async_setup_component(hass, REPAIRS_DOMAIN, {})
    registry = ir.async_get(hass)
    events = async_capture_events(hass, EVENT_ISSUE_FIXED)

    await hass.services.async_call(
        DOMAIN,
        "create_issue",
        {
            "issue_id": "furnace_filter_overdue",
            "title": "Furnace filter overdue",
            "description": "2 days overdue",
            "fixable": True,
        },
        blocking=True,
    )
    issue = registry.async_get_issue(DOMAIN, "furnace_filter_overdue")
    assert issue.is_fixable is True
    assert issue.translation_key == "fixable_issue"

    client = await hass_client()
    resp = await client.post(
        "/api/repairs/issues/fix",
        json={"handler": DOMAIN, "issue_id": "furnace_filter_overdue"},
    )
    assert resp.status == HTTPStatus.OK
    data = await resp.json()
    assert data["step_id"] == "confirm"
    assert data["description_placeholders"] == {
        "title": "Furnace filter overdue",
        "description": "2 days overdue",
    }
    assert events == []

    resp = await client.post(f"/api/repairs/issues/fix/{data['flow_id']}")
    assert resp.status == HTTPStatus.OK
    assert (await resp.json())["type"] == "create_entry"
    await hass.async_block_till_done()

    assert len(events) == 1
    assert events[0].data == {"issue_id": "furnace_filter_overdue"}
    assert registry.async_get_issue(DOMAIN, "furnace_filter_overdue") is None
