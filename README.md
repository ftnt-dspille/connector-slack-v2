# Slack v2 for FortiSOAR

41 operations for messages, channels, people, user groups and files, and a bot that lets people answer playbook approvals and start
playbooks from Slack. Written from scratch on Slack's public API. It installs beside FortiSOAR's own Slack connector.

What is different from the Slack connector 3.3.1:

| | Slack 3.3.1 | Slack v2 |
|---|---|---|
| Who answered an approval | not passed on | `slack_user_name`, `slack_user_email` and `slack_user_id` in the step's `input` |
| Who may use the bot | everyone in the workspace | everyone, or only the people and user groups you name |
| Server URL and Verify SSL | operations only | operations, files and the bot |
| Upload File | uses a method Slack has switched off | uses the current one |
| Channel and user fields | ID or name, depending on the operation | pick from a list, or enter a name, an ID or an email address |

Tested against a Slack mock that keeps its state, not yet against a real Slack workspace.

## Set up

1. **Create the app.** Open https://api.slack.com/apps, choose *Create New App*, *From a manifest*, pick the workspace and paste
   [docs/slack-app-manifest.yaml](docs/slack-app-manifest.yaml). Remove scopes you do not need ([docs/permissions.md](docs/permissions.md)).
2. **Install it** under *Install App*. Copy the *Bot User OAuth Token* (`xoxb-`) into **Bot Token**.
3. **For the bot**, open *Basic Information*, *App-Level Tokens*, and generate a token with the scope `connections:write`. Tick **Enable Slack
   Bot** and enter the token (`xapp-`) as **App Token**. FortiSOAR opens the connection to `wss-*.slack.com` on port 443; nothing has to reach FortiSOAR.
4. **Allowed Users** is worth filling in: without it, everyone in the workspace can start your bot playbooks and answer any form they can see.
5. Save. The health check signs in, and tells you when the bot is not listening.
6. **For approvals**, run the operation *Use for Manual Inputs* once. It makes FortiSOAR hand its Slack forms to this connector.

Run one bot per Slack app. Two bots on the same app, for example this one and the older connector's, each receive only a part of the answers.

## Approvals

In a Manual Input step, allow answers without a FortiSOAR login, choose Slack as the channel, and enter an email address or a channel (or several,
separated by commas) as recipient. The form shows text, numbers, dates, lists, picklists and records. After the answer the form is replaced by
who chose what. Read the person from `vars.steps.<step>.input.slack_user_email`.

A picklist or record list with more than 100 entries: Slack shows 100 at most, so records become a text field and picklists are cut, with a note.

## Commands

A playbook is a command when it is active and has the tag `bot_enabled` plus one more tag, which is the command. `/fortisoar enrichIP 203.0.113.45`,
`@FortiSOAR enrichIP 203.0.113.45` and a direct message `enrichIP 203.0.113.45` all start the playbook tagged `enrichIP`. The words after the command
go into its first parameter. `vars.bot_context` has `channel_id`, `ts`, `user_id`, `user_name`, `user_email` and `text`, so the playbook can answer
in place. `help` lists the commands. A shortcut in the Slack app starts the playbook whose tag is its callback ID (a leading `fsr_` is ignored).

## Moving from the older connector

The operations keep their names and fields, so a step mostly needs the new connector picked. Get User List and Get Channels List return everything
unless a limit is set. Create a configuration here with the same two tokens, run *Use for Manual Inputs*, and switch off the bot of the older one.

## Trouble

| What you see | Why |
|---|---|
| `missing_scope` | the message names the scope; add it in the Slack app and install the app again |
| `not_in_channel` | invite the app, or run *Join Channel* |
| "The bot is not running" | save the configuration again; its log is `/var/log/cyops/cyops-integrations/slack-v2-bot.log` |
| No form in Slack | the step does not allow answers without a login, or *Use for Manual Inputs* was not run |

## Sample playbooks

Open an incident channel, ask before isolating a computer, warn a person about their account, finish an incident channel, and the command `whois`.
They are in the collection "Sample - Slack v2" after installing.

## Development

`python3 scripts/build_info.py` writes `info.json` and the permission table, `scripts/build_playbooks.sh` the playbooks. The tests start the real bot
process and need [mockpack](tests/conftest.py)'s Slack pack; no FortiSOAR and no Slack.
