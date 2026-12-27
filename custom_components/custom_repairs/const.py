"""Constants for Custom Repairs."""

DOMAIN = "custom_repairs"

SERVICE_CREATE_ISSUE = "create_issue"
SERVICE_DELETE_ISSUE = "delete_issue"

ATTR_ISSUE_ID = "issue_id"
ATTR_TITLE = "title"
ATTR_DESCRIPTION = "description"
ATTR_SEVERITY = "severity"
ATTR_FIXABLE = "fixable"
ATTR_LEARN_MORE_URL = "learn_more_url"

# Translation keys in translations/en.json. A fixable issue shows its text in the
# fix flow's confirm step instead of on the issue itself.
TRANSLATION_KEY_ISSUE = "issue"
TRANSLATION_KEY_FIXABLE_ISSUE = "fixable_issue"

# Fired when the user confirms the fix flow of a fixable issue.
EVENT_ISSUE_FIXED = f"{DOMAIN}_issue_fixed"

# --- Reminders (config subentries) ---

SUBENTRY_TYPE_REMINDER = "reminder"
PLATFORMS = ["button", "date", "sensor"]

CONF_INTERVAL_DAYS = "interval_days"
CONF_WARN_DAYS_BEFORE = "warn_days_before"
CONF_INITIAL_LAST_DONE = "initial_last_done"
CONF_DEVICE_ID = "device_id"
CONF_SEVERITY = "severity"
CONF_NOTIFY = "notify"
CONF_NOTIFY_TIME = "notify_time"
CONF_NOTIFY_REPEAT_DAYS = "notify_repeat_days"
CONF_DONE_ENTITY = "done_entity"
CONF_DONE_STATE = "done_state"
CONF_DONE_FOR = "done_for"
CONF_DONE_MODE = "done_mode"
CONF_DONE_ONLY_WHEN_DUE = "done_only_when_due"
CONF_DONE_COOLDOWN_HOURS = "done_cooldown_hours"

NOTIFY_NONE = "none"
DONE_MODE_ASK = "ask"
DONE_MODE_AUTO = "auto"

DEFAULT_INTERVAL_DAYS = 90
DEFAULT_WARN_DAYS_BEFORE = 7
DEFAULT_NOTIFY_TIME = "09:00:00"
DEFAULT_NOTIFY_REPEAT_DAYS = 2
DEFAULT_DONE_STATE = "on"
DEFAULT_DONE_COOLDOWN_HOURS = 12

STATUS_OK = "ok"
STATUS_DUE_SOON = "due_soon"
STATUS_OVERDUE = "overdue"
STATUSES = [STATUS_OK, STATUS_DUE_SOON, STATUS_OVERDUE]

# Where a "mark done" came from (logbook + event data).
SOURCE_BUTTON = "button"
SOURCE_DATE = "date"
SOURCE_REPAIRS = "repairs"
SOURCE_NOTIFICATION = "notification"
SOURCE_SENSOR = "sensor"
SOURCE_ACTION = "action"

TRANSLATION_KEY_REMINDER_DUE = "reminder_due"
TRANSLATION_KEY_REMINDER_CONFIRM = "reminder_confirm"
TRANSLATION_KEY_NOTIFY_MISSING = "notify_missing"

# Fired when a reminder is marked done (any source).
EVENT_REMINDER_DONE = f"{DOMAIN}_reminder_done"

SERVICE_MARK_DONE = "mark_done"
ATTR_DATE = "date"

NOTIFICATION_ACTION_PREFIX = "CUSTOM_REPAIRS_DONE_"
NOTIFICATION_ACTION_NOT_NOW = "CUSTOM_REPAIRS_NOT_NOW"
