"""Config flow for Custom Repairs. No options: adding it just enables the services."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN


class CustomRepairsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Single-instance config flow (enforced by single_config_entry in the manifest)."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm and create the entry."""
        if user_input is not None:
            return self.async_create_entry(title="Custom Repairs", data={})
        return self.async_show_form(step_id="user")
