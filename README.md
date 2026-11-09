# Custom Repairs

A small Home Assistant custom integration that lets automations and scripts create and delete issues in **Settings → Repairs**.

Built for the furnace filter reminder, but it works for any reminder.

## Actions

### `custom_repairs.create_issue`

Creates an issue, or updates it if the `issue_id` already exists.

| Field | Required | Notes |
|---|---|---|
| `issue_id` | yes | lowercase + underscores, e.g. `furnace_filter_overdue` |
| `title` | yes | shown in the Repairs list |
| `description` | yes | shown when the issue is opened; Markdown works |
| `severity` | no | `warning` (default), `error`, `critical` |
| `fixable` | no | `true` adds a **Submit** button in Repairs (see below) |
| `learn_more_url` | no | link shown with the issue |

Issues are persistent: they survive restarts until deleted or fixed.

### `custom_repairs.delete_issue`

Removes an issue by `issue_id`. Does nothing if it doesn't exist.

### Fixable issues

With `fixable: true`, opening the issue in Repairs shows the description and a **Submit** button. Submitting removes the issue and fires this event:

```yaml
event_type: custom_repairs_issue_fixed
data:
  issue_id: furnace_filter_overdue
```

Trigger an automation on that event to act on it (e.g. reset the filter date).

## Install

1. Copy `custom_components/custom_repairs/` into your HA config folder, so you end up with `/config/custom_components/custom_repairs/manifest.json`. Use the File editor app, Samba share, or the SSH app.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration → Custom Repairs**, then **Submit**.

## Tests

```bash
pip install pytest-homeassistant-custom-component
pytest
```
