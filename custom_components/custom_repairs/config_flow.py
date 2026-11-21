"""Config flow for Custom Repairs, plus the "Add reminder" subentry flow."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DEVICE_ID,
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
    DEFAULT_INTERVAL_DAYS,
    DEFAULT_NOTIFY_REPEAT_DAYS,
    DEFAULT_NOTIFY_TIME,
    DEFAULT_WARN_DAYS_BEFORE,
    DOMAIN,
    DONE_MODE_ASK,
    DONE_MODE_AUTO,
    NOTIFY_NONE,
    SUBENTRY_TYPE_REMINDER,
)

CONF_NAME = "name"
SECTION_NOTIFICATIONS = "notifications"
SECTION_AUTO_DONE = "auto_done"

# Notify actions that need a target or aren't a phone/person notifier.
_SKIP_NOTIFY = {"send_message", "persistent_notification", "notify"}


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

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_TYPE_REMINDER: ReminderSubentryFlow}


def _number(minimum: int, maximum: int, unit: str | None = None) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=1,
            mode=selector.NumberSelectorMode.BOX,
            unit_of_measurement=unit,
        )
    )


class ReminderSubentryFlow(ConfigSubentryFlow):
    """Add or reconfigure a reminder."""

    def _notify_options(self) -> list[str]:
        services = sorted(
            f"notify.{name}"
            for name in self.hass.services.async_services_for_domain("notify")
            if name not in _SKIP_NOTIFY
        )
        return [NOTIFY_NONE, *services]

    def _schema(self, *, include_last_done: bool) -> vol.Schema:
        main: dict[Any, Any] = {
            vol.Required(CONF_NAME): selector.TextSelector(),
            vol.Required(CONF_INTERVAL_DAYS, default=DEFAULT_INTERVAL_DAYS): _number(1, 3650, "days"),
            vol.Required(CONF_WARN_DAYS_BEFORE, default=DEFAULT_WARN_DAYS_BEFORE): _number(0, 365, "days"),
        }
        if include_last_done:
            main[vol.Required(CONF_INITIAL_LAST_DONE, default=dt_util.now().date().isoformat())] = (
                selector.DateSelector()
            )
        main |= {
            vol.Optional(CONF_DEVICE_ID): selector.DeviceSelector(),
            vol.Required(CONF_SEVERITY, default="warning"): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=["warning", "error", "critical"],
                    translation_key="severity",
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(SECTION_NOTIFICATIONS): section(
                vol.Schema(
                    {
                        vol.Required(CONF_NOTIFY, default=NOTIFY_NONE): selector.SelectSelector(
                            selector.SelectSelectorConfig(
                                options=self._notify_options(),
                                translation_key="notify",
                                mode=selector.SelectSelectorMode.DROPDOWN,
                                custom_value=True,
                            )
                        ),
                        vol.Required(CONF_NOTIFY_TIME, default=DEFAULT_NOTIFY_TIME): selector.TimeSelector(),
                        vol.Required(
                            CONF_NOTIFY_REPEAT_DAYS, default=DEFAULT_NOTIFY_REPEAT_DAYS
                        ): _number(1, 365, "days"),
                    }
                ),
                {"collapsed": False},
            ),
            vol.Required(SECTION_AUTO_DONE): section(
                vol.Schema(
                    {
                        vol.Optional(CONF_DONE_ENTITY): selector.EntitySelector(
                            selector.EntitySelectorConfig(
                                domain=["binary_sensor", "sensor", "input_boolean", "switch", "event"]
                            )
                        ),
                        vol.Required(CONF_DONE_STATE, default=DEFAULT_DONE_STATE): selector.TextSelector(),
                        vol.Optional(CONF_DONE_FOR): selector.DurationSelector(),
                        vol.Required(CONF_DONE_MODE, default=DONE_MODE_ASK): selector.SelectSelector(
                            selector.SelectSelectorConfig(
                                options=[DONE_MODE_ASK, DONE_MODE_AUTO],
                                translation_key="done_mode",
                            )
                        ),
                        vol.Required(CONF_DONE_ONLY_WHEN_DUE, default=True): selector.BooleanSelector(),
                        vol.Required(
                            CONF_DONE_COOLDOWN_HOURS, default=DEFAULT_DONE_COOLDOWN_HOURS
                        ): _number(0, 720, "h"),
                    }
                ),
                {"collapsed": True},
            ),
        }
        return vol.Schema(main)

    @staticmethod
    def _flatten(user_input: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        data = dict(user_input)
        name = str(data.pop(CONF_NAME)).strip()
        for key in (SECTION_NOTIFICATIONS, SECTION_AUTO_DONE):
            data |= data.pop(key, {})
        for key in (CONF_INTERVAL_DAYS, CONF_WARN_DAYS_BEFORE, CONF_NOTIFY_REPEAT_DAYS):
            data[key] = int(data[key])
        data[CONF_DONE_COOLDOWN_HOURS] = int(data[CONF_DONE_COOLDOWN_HOURS])
        return name, data

    @staticmethod
    def _validate(name: str, data: dict[str, Any]) -> dict[str, str]:
        errors: dict[str, str] = {}
        if not name:
            errors[CONF_NAME] = "name_required"
        if data[CONF_WARN_DAYS_BEFORE] >= data[CONF_INTERVAL_DAYS]:
            # Otherwise the reminder would never be "ok".
            errors[CONF_WARN_DAYS_BEFORE] = "warn_not_before_interval"
        return errors

    @staticmethod
    def _nest(name: str, data: dict[str, Any]) -> dict[str, Any]:
        """Turn stored data back into form values (for reconfigure)."""
        notifications = {k: data[k] for k in (CONF_NOTIFY, CONF_NOTIFY_TIME, CONF_NOTIFY_REPEAT_DAYS) if k in data}
        auto_done = {
            k: data[k]
            for k in (
                CONF_DONE_ENTITY,
                CONF_DONE_STATE,
                CONF_DONE_FOR,
                CONF_DONE_MODE,
                CONF_DONE_ONLY_WHEN_DUE,
                CONF_DONE_COOLDOWN_HOURS,
            )
            if k in data
        }
        main = {k: v for k, v in data.items() if k not in notifications and k not in auto_done}
        return {
            CONF_NAME: name,
            **main,
            SECTION_NOTIFICATIONS: notifications,
            SECTION_AUTO_DONE: auto_done,
        }

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        schema = self._schema(include_last_done=True)
        if user_input is not None:
            name, data = self._flatten(user_input)
            if not (errors := self._validate(name, data)):
                return self.async_create_entry(title=name, data=data)
            schema = self.add_suggested_values_to_schema(schema, user_input)
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        suggested = self._nest(subentry.title, dict(subentry.data))
        if user_input is not None:
            name, data = self._flatten(user_input)
            if not (errors := self._validate(name, data)):
                # The last-done date lives in the reminder's Last done entity
                # now; keep the original seed value untouched.
                if CONF_INITIAL_LAST_DONE in subentry.data:
                    data[CONF_INITIAL_LAST_DONE] = subentry.data[CONF_INITIAL_LAST_DONE]
                return self.async_update_and_abort(
                    self._get_entry(), subentry, title=name, data=data
                )
            suggested = user_input
        schema = self.add_suggested_values_to_schema(
            self._schema(include_last_done=False), suggested
        )
        return self.async_show_form(
            step_id="reconfigure", data_schema=schema, errors=errors
        )
