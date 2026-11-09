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

# Translation keys in strings.json. A fixable issue shows its text in the
# fix flow's confirm step instead of on the issue itself.
TRANSLATION_KEY_ISSUE = "issue"
TRANSLATION_KEY_FIXABLE_ISSUE = "fixable_issue"

# Fired when the user confirms the fix flow of a fixable issue.
EVENT_ISSUE_FIXED = f"{DOMAIN}_issue_fixed"
