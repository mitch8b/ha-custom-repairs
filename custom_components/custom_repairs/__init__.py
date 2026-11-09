"""Custom Repairs: create and delete Repairs issues from automations and scripts."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.typing import ConfigType

from .const import (
    ATTR_DESCRIPTION,
    ATTR_FIXABLE,
    ATTR_ISSUE_ID,
    ATTR_LEARN_MORE_URL,
    ATTR_SEVERITY,
    ATTR_TITLE,
    DOMAIN,
    SERVICE_CREATE_ISSUE,
    SERVICE_DELETE_ISSUE,
    TRANSLATION_KEY_FIXABLE_ISSUE,
    TRANSLATION_KEY_ISSUE,
)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SEVERITIES = [s.value for s in ir.IssueSeverity]

# Issues are persistent (stored in .storage), so cap their size.
MAX_ISSUE_ID_LENGTH = 64
MAX_TITLE_LENGTH = 255
MAX_DESCRIPTION_LENGTH = 4096

ISSUE_ID = vol.All(cv.slug, vol.Length(min=1, max=MAX_ISSUE_ID_LENGTH))

CREATE_ISSUE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ISSUE_ID): ISSUE_ID,
        vol.Required(ATTR_TITLE): vol.All(
            cv.string, vol.Length(min=1, max=MAX_TITLE_LENGTH)
        ),
        vol.Required(ATTR_DESCRIPTION): vol.All(
            cv.string, vol.Length(min=1, max=MAX_DESCRIPTION_LENGTH)
        ),
        vol.Optional(ATTR_SEVERITY, default=ir.IssueSeverity.WARNING.value): vol.In(
            SEVERITIES
        ),
        vol.Optional(ATTR_FIXABLE, default=False): cv.boolean,
        vol.Optional(ATTR_LEARN_MORE_URL): cv.url,
    }
)

DELETE_ISSUE_SCHEMA = vol.Schema({vol.Required(ATTR_ISSUE_ID): ISSUE_ID})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services."""

    @callback
    def create_issue(call: ServiceCall) -> None:
        """Create or update a Repairs issue. Re-creating an issue_id updates it."""
        fixable: bool = call.data[ATTR_FIXABLE]
        ir.async_create_issue(
            hass,
            DOMAIN,
            call.data[ATTR_ISSUE_ID],
            is_fixable=fixable,
            # Persistent so the issue survives a restart until it is deleted or fixed.
            is_persistent=True,
            severity=ir.IssueSeverity(call.data[ATTR_SEVERITY]),
            translation_key=(
                TRANSLATION_KEY_FIXABLE_ISSUE if fixable else TRANSLATION_KEY_ISSUE
            ),
            translation_placeholders={
                ATTR_TITLE: call.data[ATTR_TITLE],
                ATTR_DESCRIPTION: call.data[ATTR_DESCRIPTION],
            },
            learn_more_url=call.data.get(ATTR_LEARN_MORE_URL),
        )

    @callback
    def delete_issue(call: ServiceCall) -> None:
        """Delete a Repairs issue created by this integration. Unknown IDs are ignored."""
        ir.async_delete_issue(hass, DOMAIN, call.data[ATTR_ISSUE_ID])

    # Admin-only: Repairs is an admin surface, and an issue can carry a link
    # (learn_more_url). Non-admin users must not be able to plant or clear
    # issues. Automations and scripts run without a user and are allowed.
    async_register_admin_service(
        hass, DOMAIN, SERVICE_CREATE_ISSUE, create_issue, schema=CREATE_ISSUE_SCHEMA
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_DELETE_ISSUE, delete_issue, schema=DELETE_ISSUE_SCHEMA
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up from a config entry. The services live in async_setup."""
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return True
