# Custom Repairs

A small Home Assistant custom integration that lets automations and scripts create and delete issues in **Settings → Repairs**.

Built for a furnace filter reminder, but it works for any reminder.

## Actions

Both actions are **admin-only**: a non-admin user calling them gets `Unauthorized`. Automations and scripts run without a user, so they can always call them.

### `custom_repairs.create_issue`

Creates an issue, or updates it if the `issue_id` already exists.

| Field | Required | Notes |
|---|---|---|
| `issue_id` | yes | lowercase + underscores, max 64 chars, e.g. `furnace_filter_overdue` |
| `title` | yes | shown in the Repairs list, max 255 chars |
| `description` | yes | shown when the issue is opened; Markdown works; max 4096 chars |
| `severity` | no | `warning` (default), `error`, `critical` |
| `fixable` | no | `true` adds a **Submit** button in Repairs (see below) |
| `learn_more_url` | no | `http`/`https` link shown with the issue |

Issues are persistent: they survive restarts until deleted or fixed.

### `custom_repairs.delete_issue`

Removes an issue by `issue_id`. Does nothing if it doesn't exist. It can only remove issues this integration created.

### Fixable issues

With `fixable: true`, opening the issue in Repairs shows the description and a **Submit** button. Submitting removes the issue and fires this event:

```yaml
event_type: custom_repairs_issue_fixed
data:
  issue_id: furnace_filter_overdue
```

Trigger an automation on that event to act on it (e.g. reset the filter date).

## Example

```yaml
actions:
  - action: custom_repairs.create_issue
    data:
      issue_id: furnace_filter_overdue
      title: Furnace filter overdue
      description: The furnace filter is 2 days overdue.
      fixable: true
```

## Blueprint: maintenance reminder

`blueprints/automation/custom_repairs/maintenance_reminder.yaml` turns a date helper into a full recurring reminder, with no YAML to write:

- A heads-up notification a few days before it's due.
- A notification on the due day and every few days after, plus a **Repairs** item that's refreshed daily.
- **Mark done** from a button helper, the notification's action, **Submit** in Repairs, or a sensor (e.g. motion or contact on the filter cover). The sensor can mark it done automatically or ask you first, and by default it's ignored until the reminder is close to due.

**Set up:** create a **Date** helper (Settings → Devices & services → Helpers → Date and/or time → Date), and optionally a **Button** helper. Then **Settings → Automations → Blueprints → Maintenance reminder → Create automation**.

**Install the blueprint:** copy the file to `/config/blueprints/automation/custom_repairs/` and reload automations. Once the repo is public, use **Import blueprint** with the file's GitHub URL instead.

## Known limitations

- If you **Ignore** an issue in Repairs, it stays ignored when your automation re-creates the same `issue_id`. Home Assistant only shows it again after it has been deleted and created again.
- The description is rendered as Markdown. Home Assistant's frontend sanitizes HTML, but be aware of this if you template untrusted text (for example, a state from a cloud integration) into it.

## Install

### HACS (once the repo is public)

1. **HACS → ⋮ → Custom repositories**, add `https://github.com/mitch8b/HA-Filter-Integration` with type **Integration**.
2. Find **Custom Repairs** in HACS, **Download**, then restart Home Assistant.
3. **Settings → Devices & services → Add integration → Custom Repairs**, then **Submit**.

HACS then offers updates in **Settings → Updates** whenever a new release is published.

### Manual

1. Copy `custom_components/custom_repairs/` into your HA config folder, so you end up with `/config/custom_components/custom_repairs/manifest.json`. Use the File editor app, Samba share, or the SSH app.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration → Custom Repairs**, then **Submit**.

## Remove

1. Delete any automations or scripts that call `custom_repairs.*`.
2. **Settings → Devices & services → Custom Repairs → ⋮ → Delete**. Issues it created are left in Repairs; delete them first with `custom_repairs.delete_issue` if you want them gone.
3. Delete `/config/custom_components/custom_repairs/` and restart Home Assistant.

## Development

```bash
uv venv --python 3.14
uv pip install -r requirements_test.txt
uv run pytest --cov=custom_components.custom_repairs
```

CI (`.github/workflows/ci.yml`) runs on every push and PR, and weekly:

- **hassfest**: Home Assistant's official validator for manifest, services, translations and icons.
- **tests (pinned HA)**: against the HA version pinned in `requirements_test.txt`.
- **tests (latest HA)**: against the newest HA release, to catch breaking changes before you upgrade.
- **HACS validation**: checks the repo meets HACS requirements (`hacs.json`, manifest, README, topics). Skipped while the repo is private, because the HACS validator only works on public repos.

Dependabot opens weekly PRs to bump the pinned HA test version and the pinned GitHub Actions.

### Releasing

HACS uses GitHub releases as versions.

1. Bump `version` in `custom_components/custom_repairs/manifest.json` and commit.
2. `git tag v<version> && git push origin v<version>` (e.g. `v1.2.0`).
3. `.github/workflows/release.yml` checks the tag matches the manifest version and publishes a release with generated notes.

### Before making the repo public

1. Confirm the pre-rewrite commits are gone: `https://github.com/mitch8b/HA-Filter-Integration/commit/7d11ff5` and `.../commit/decd1d3` should 404. If not, ask GitHub Support to purge cached views.
2. Make the repo public, then re-run CI and check the **HACS validation** job passes (it's skipped while private).
3. Add it in HACS as a custom repository (see Install).
