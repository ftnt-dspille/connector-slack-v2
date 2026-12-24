# What this connector is built on

Grades: D = read in Slack's documentation, C = seen in working code or on a FortiSOAR, V = verify on a real workspace.

| Fact | Grade | Source |
|---|---|---|
| Web API: `POST <server>/api/<method>`, form fields, bearer token, `ok: false` with an `error` code at HTTP 200 | D | docs.slack.dev/reference/methods |
| Bot scopes per method (`scripts/slack_scopes.json`) | D, V | the front matter of each method page |
| 429 with `Retry-After` when a method is called too often | D | docs.slack.dev, rate limits |
| `cursor` / `next_cursor` paging | D | the list methods |
| Files: `files.getUploadURLExternal`, send the bytes, `files.completeUploadExternal`. `files.upload` is switched off | D | the method pages |
| Socket Mode: `apps.connections.open`, `hello`, `disconnect`, acknowledge by `envelope_id`, 10 connections at most | D | docs.slack.dev, using Socket Mode |
| Blocks: 50 per message, 100 options, 75 characters in an option's text and 150 in its value | D | docs.slack.dev, Block Kit |
| FortiSOAR hands a manual input to the operation `send_input` of the connector named in its "Slack" notification channel | C | read on a FortiSOAR 8 appliance |
| An answer goes to `wfinput_resume` with `step_id`, `manual_input_id`, `step_iri`; extra `input` keys reach the playbook | C | tried on a FortiSOAR 8 appliance |
| Bot playbooks carry the tag `bot_enabled` and a tag for the command | C | the "FortiSOAR for Slack" solution pack |

## Verify on a real workspace
- Each operation with only its listed scopes, and the 403-like `missing_scope` answer without them.
- A form with every field type, in a channel and in a direct message, on the phone app too.
- The hourly renewal of the connection, and a second FortiSOAR node connected at the same time.
- An app token whose `connections:write` scope is missing.
