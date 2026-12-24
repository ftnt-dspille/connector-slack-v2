# Permissions

Bot token scopes per operation. Source: the method pages on docs.slack.dev. Where two are listed for a channel, the first
is for public channels and the second for private ones. Not checked one by one against a live workspace.

| Operation | Slack method | Scopes | Changes something |
|---|---|---|---|
| Send Message | `chat.postMessage` | `chat:write` | yes |
| Send Manual Input/Approval Form to Slack | `chat.postMessage` | `chat:write` | yes |
| Send Message Only One Person Sees | `chat.postEphemeral` | `chat:write` | yes |
| Update Message | `chat.update` | `chat:write` | yes |
| Delete Message | `chat.delete` | `chat:write` | yes |
| Get Message Link | `chat.getPermalink` | none | no |
| Get Message History | `conversations.history` | `channels:history`, `groups:history` | no |
| Get Conversations Replies | `conversations.replies` | `channels:history`, `groups:history` | no |
| Add Reactions | `reactions.add` | `reactions:write` | yes |
| Remove Reaction | `reactions.remove` | `reactions:write` | yes |
| Pin Message | `pins.add` | `pins:write` | yes |
| Unpin Message | `pins.remove` | `pins:write` | yes |
| Get Pinned Items | `pins.list` | `pins:read` | no |
| Get Emojis | `emoji.list` | `emoji:read` | no |
| Create Channel | `conversations.create` | `channels:manage`, `groups:write` | yes |
| Create Multi Person Direct Message | `conversations.open` | `im:write`, `mpim:write` | yes |
| Get Channels List | `conversations.list` | `channels:read`, `groups:read` | no |
| Search Channel | `conversations.list` | `channels:read`, `groups:read` | no |
| Get Channel Information | `conversations.info` | `channels:read`, `groups:read` | no |
| Get Channel Members | `conversations.members` | `channels:read`, `groups:read` | no |
| Rename Channel | `conversations.rename` | `channels:manage`, `groups:write` | yes |
| Set Channel Topic | `conversations.setTopic` | `channels:write.topic`, `groups:write.topic` | yes |
| Set Channel Description | `conversations.setPurpose` | `channels:write.topic`, `groups:write.topic` | yes |
| Invite Users To Channel | `conversations.invite` | `channels:write.invites`, `groups:write.invites` | yes |
| Remove User From Channel | `conversations.kick` | `channels:manage`, `groups:write` | yes |
| Join Channel | `conversations.join` | `channels:join` | yes |
| Leave Channel | `conversations.leave` | `channels:manage`, `groups:write` | yes |
| Archive Channel | `conversations.archive` | `channels:manage`, `groups:write` | yes |
| Unarchive Channel | `conversations.unarchive` | `channels:manage`, `groups:write` | yes |
| Close Channel | `conversations.close` | `im:write`, `mpim:write` | yes |
| Get User List | `users.list` | `users:read` | no |
| Get User Information | `users.info`, `users.lookupByEmail`, `users.list` | `users:read`, `users:read.email` | no |
| Create User Group | `usergroups.create` | `usergroups:write` | yes |
| Get User Groups | `usergroups.list` | `usergroups:read` | no |
| Get Users from User Group | `usergroups.users.list` | `usergroups:read` | no |
| Update Users in User Group | `usergroups.users.update` | `usergroups:write` | yes |
| Upload File | `files.getUploadURLExternal`, `files.completeUploadExternal` | `files:write` | yes |
| Get File Information | `files.info` | `files:read` | no |
| Delete File | `files.delete` | `files:write` | yes |
| Call Any Slack Method | the one you name | that method's | depends |
| Use for Manual Inputs | none | none, a FortiSOAR setting | yes |

Names, email addresses and dropdowns are turned into IDs first. That adds `channels:read` (and `groups:read`) for channel names,
`users:read` for people and `users:read.email` for email addresses. With IDs only, those scopes are not needed.

The bot needs `chat:write`, `commands`, `app_mentions:read`, `im:history`, `users:read` and `users:read.email`, plus `usergroups:read` when
Allowed Users names a user group. The app-level token needs `connections:write`.
