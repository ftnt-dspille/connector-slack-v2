#!/usr/bin/env python3
"""Writes slack-v2/info.json and docs/permissions.md. Edit the definitions here, never the generated files.

scripts/slack_scopes.json holds the bot scopes per method as printed on docs.slack.dev/reference/methods.
scripts/output_schemas.json is written by the test run against the mock (see tests/test_operations.py)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = '1.0.0'
SCOPES = json.loads((ROOT / 'scripts/slack_scopes.json').read_text())
SCHEMAS = ROOT / 'scripts/output_schemas.json'
SCHEMAS = json.loads(SCHEMAS.read_text()) if SCHEMAS.exists() else {}


def field(name, title, kind='text', help='', need=False, **more):
    return {'name': name, 'title': title, 'type': kind, 'required': need, 'editable': True, 'visible': True,
            'description': help, 'tooltip': help, **more}


def flag(name, title, help, value=False):
    return field(name, title, 'checkbox', help, value=value)


def pick(name, title, options, help, value=None, need=True, onchange=None):
    more = {'options': options, 'value': value or options[0]}
    if onchange:
        more['onchange'] = onchange
    return field(name, title, 'select', help, need, **more)


def channel(help='Pick a channel, or enter its name or ID.', need=True, name='channel', title='Channel'):
    return field(name, title, 'select', help, need, apiOperation='get_channel_options', placeholder='#soc-alerts')


def user(help='Pick a person, or enter an email address or user ID.', name='user'):
    return field(name, 'User', 'select', help, True, apiOperation='get_user_options', placeholder='j.doe@example.com')


def group():
    return field('usergroup', 'User Group', 'select', 'Pick a user group, or enter its handle or ID.', True,
                 apiOperation='get_group_options', placeholder='@soc-oncall')


def people(name='users', help='Email addresses or user IDs, separated by commas.'):
    return field(name, 'Users', 'text', help, True, placeholder='j.doe@example.com, U012ABCDEF')


STAMP = 'Timestamp of the message, the "ts" that Send Message returns, for example 1712345678.000100.'
TS = field('timestamp', 'Message Timestamp', 'text', STAMP, True)
THREAD = field('thread_ts', 'Thread Timestamp', 'text', 'To answer in a thread: the timestamp of its first message.')
MESSAGE = field('message', 'Message', 'textarea', 'The text, in Slack markup: *bold*, _italic_, `code`, '
                '<https://example.com|link>. With blocks it is what the notification shows.', True)
BLOCKS = field('blocks', 'Blocks', 'textarea', '(Optional) Block Kit JSON: a list of blocks, or what the Block Kit '
               'Builder copies.')
CURSOR = field('cursor', 'Cursor', 'text', '(Optional) next_cursor of an earlier answer, to go on where it stopped.')
INCLUSIVE = flag('inclusive', 'Inclusive', 'Include messages with exactly the Oldest or Latest time.')
WHEN = [field('oldest', 'Oldest', 'datetime', '(Optional) Only messages after this time.'),
        field('latest', 'Latest', 'datetime', '(Optional) Only messages before this time.')]
TEAM = field('team_id', 'Workspace ID', 'text', '(Optional) Only for an app installed on an Enterprise organization.')
HOW = pick('search_type', 'Search Type', ['Exact', 'Contains', 'Starts With', 'Ends With'], 'How the name must match.')
COUNT = flag('include_count', 'Include User Count', 'Add the number of people in each user group.')
FILE_ID = field('file_id', 'File ID', 'text', 'The ID of the file, for example F012ABCDEF.', True)


def limit(default):
    return field('limit', 'Limit', 'integer', '(Optional) How many to return. Pages are fetched for you. %s' % default)


def value(help, extra=()):
    return [field('value', 'Value', 'text', help, True), *extra]


# operation: title, what it does, category, Slack methods, fields
OPERATIONS = {
    'send_message': ('Send Message', 'Sends a message to a channel or a person, as text, blocks or both.', 'miscellaneous', ['chat.postMessage'], [
        channel('Pick a channel, or enter a name, an ID or an email address. Leave empty when Email ID is given.', False),
        field('email_id', 'Email ID', 'email', '(Optional) Writes to this person directly, instead of to the channel.'),
        MESSAGE, BLOCKS, field('attachments', 'Attachments', 'textarea', '(Optional) Legacy message attachments, as a JSON list.'),
        THREAD, flag('reply_broadcast', 'Also Send to Channel', 'Show an answer in a thread in the channel as well.')]),
    'send_input': ('Send Manual Input/Approval Form to Slack', 'Posts a playbook\'s manual input as a Slack form. FortiSOAR calls this itself when a Manual Input step uses the Slack channel. The bot must be enabled to receive the answer.', 'miscellaneous', ['chat.postMessage'], [
        field('input', 'Input', 'json', 'The manual input, as FortiSOAR hands it over.', True),
        flag('confirm_inputs', 'Confirm Inputs', 'Ask "Are you sure?" before an answer is sent.')]),
    'send_ephemeral_message': ('Send Message Only One Person Sees', 'Posts a message in a channel that only one of its members sees.', 'miscellaneous', ['chat.postEphemeral'], [channel(), user(), MESSAGE, BLOCKS, THREAD]),
    'update_message': ('Update Message', 'Replaces the text or blocks of a message the app has sent.', 'miscellaneous', ['chat.update'], [channel(), TS, MESSAGE, BLOCKS]),
    'delete_message': ('Delete Message', 'Deletes a message the app has sent.', 'miscellaneous', ['chat.delete'], [channel(), TS]),
    'get_message_link': ('Get Message Link', 'Returns the link that opens a message in Slack.', 'investigation', ['chat.getPermalink'], [channel(), TS]),
    'get_message_history': ('Get Message History', 'Returns the messages of a channel, newest first.', 'investigation', ['conversations.history'], [channel(), *WHEN, INCLUSIVE, limit('Empty: 100.'), CURSOR]),
    'get_conversations_replies': ('Get Conversations Replies', 'Returns a thread: its first message and the answers.', 'investigation', ['conversations.replies'], [
        channel(), field('ts', 'Thread Timestamp', 'text', 'Timestamp of the first message of the thread.', True), *WHEN, INCLUSIVE,
        flag('include_all_metadata', 'Include Metadata', 'Return the metadata apps attached to messages.'), limit('Empty: 100.'), CURSOR]),
    'add_reactions': ('Add Reactions', 'Puts an emoji on a message.', 'miscellaneous', ['reactions.add'], [channel(), TS, field('name', 'Emoji', 'text', 'Name of the emoji, for example white_check_mark.', True)]),
    'remove_reaction': ('Remove Reaction', 'Takes back an emoji the app has put on a message.', 'miscellaneous', ['reactions.remove'], [channel(), TS, field('name', 'Emoji', 'text', 'Name of the emoji, for example white_check_mark.', True)]),
    'pin_message': ('Pin Message', 'Pins a message to its channel.', 'miscellaneous', ['pins.add'], [channel(), TS]),
    'unpin_message': ('Unpin Message', 'Removes a pinned message from the pins of its channel.', 'miscellaneous', ['pins.remove'], [channel(), TS]),
    'get_pinned_items': ('Get Pinned Items', 'Returns what is pinned to a channel.', 'investigation', ['pins.list'], [channel()]),
    'get_emojis': ('Get Emojis', 'Returns the custom emoji of the workspace.', 'investigation', ['emoji.list'], [flag('include_categories', 'Include Categories', 'Add the standard emoji by category.')]),
    'create_channel': ('Create Channel', 'Creates a public or private channel.', 'miscellaneous', ['conversations.create'], [
        field('name', 'Name', 'text', 'Lowercase letters, digits, hyphens and underscores, 80 at most.', True, placeholder='incident-1041'),
        flag('is_private', 'Private', 'Only invited people see the channel.')]),
    'create_multi_person_direct_message': ('Create Multi Person Direct Message', 'Opens a direct message with one or more people, or an existing one by its ID.', 'miscellaneous', ['conversations.open'], [
        pick('create_by', 'Create By', ['User Emails', 'Channels'], 'What you have: the people, or the ID of the conversation.', onchange={
            'User Emails': [people('user_mail_list')],
            'Channels': [field('channel', 'Channel', 'text', 'ID of the direct message to open again.', True)]})]),
    'list_channels': ('Get Channels List', 'Returns the channels the app can see.', 'investigation', ['conversations.list'], [
        field('types', 'Types', 'multiselect', '(Optional) Kinds of conversations. Empty: public channels.', options=['Public Channel', 'Private Channel', 'Group messaging', 'Direct Messages']),
        flag('exclude_archived', 'Exclude Archived', 'Leave out archived channels.'), limit('Empty: all.'), CURSOR]),
    'search_channel': ('Search Channel', 'Finds channels by name.', 'investigation', ['conversations.list'], [field('search_name', 'Name', 'text', 'The name, or a part of it.', True), HOW]),
    'get_channel_info': ('Get Channel Information', 'Returns the details of one channel.', 'investigation', ['conversations.info'], [
        channel(), flag('include_locale', 'Include Locale', 'Add the language of the channel.'), flag('include_num_members', 'Include Member Count', 'Add the number of members.')]),
    'get_channel_members': ('Get Channel Members', 'Returns the user IDs of the members of a channel.', 'investigation', ['conversations.members'], [channel(), limit('Empty: all.'), CURSOR]),
    'rename_channel': ('Rename Channel', 'Renames a channel the app has created.', 'miscellaneous', ['conversations.rename'], [channel(), field('name', 'New Name', 'text', 'Lowercase letters, digits, hyphens and underscores, 80 at most.', True)]),
    'set_channel_topic': ('Set Channel Topic', 'Sets the topic shown at the top of a channel.', 'miscellaneous', ['conversations.setTopic'], [channel(), field('topic', 'Topic', 'text', 'The topic, 250 characters at most. Empty clears it.')]),
    'set_channel_purpose': ('Set Channel Description', 'Sets the description of a channel.', 'miscellaneous', ['conversations.setPurpose'], [channel(), field('purpose', 'Description', 'text', 'The description, 250 characters at most. Empty clears it.')]),
    'invite_user_to_channel': ('Invite Users To Channel', 'Adds people to a channel the app is in.', 'miscellaneous', ['conversations.invite'], [channel(), people()]),
    'remove_user_from_channel': ('Remove User From Channel', 'Removes a person from a channel.', 'containment', ['conversations.kick'], [channel(), user()]),
    'join_channel': ('Join Channel', 'Lets the app join a public channel, so it can read it. A private channel needs an invitation.', 'miscellaneous', ['conversations.join'], [channel()]),
    'leave_channel': ('Leave Channel', 'Lets the app leave a channel.', 'miscellaneous', ['conversations.leave'], [channel()]),
    'archive_channel': ('Archive Channel', 'Archives a channel, for example when its incident is closed. Its messages stay readable.', 'miscellaneous', ['conversations.archive'], [channel()]),
    'unarchive_channel': ('Unarchive Channel', 'Opens an archived channel again. Slack allows this to a bot only while it is still a member.', 'miscellaneous', ['conversations.unarchive'], [field('channel', 'Channel', 'text', 'Name or ID of the archived channel.', True)]),
    'close_channel': ('Close Channel', 'Closes a direct message for the app. To close a channel for everybody, archive it.', 'miscellaneous', ['conversations.close'], [field('channel', 'Channel', 'text', 'ID of the direct message, or the person\'s email address.', True)]),
    'list_users': ('Get User List', 'Returns the people and apps of the workspace.', 'investigation', ['users.list'], [limit('Empty: all.'), CURSOR]),
    'get_user': ('Get User Information', 'Finds a person by email address, name or ID.', 'investigation', ['users.info', 'users.lookupByEmail', 'users.list'], [
        pick('search_by', 'Search By', ['Email', 'Alias', 'Username', 'User ID'], 'What you know about the person.', onchange={
            'Email': value('The email address.'), 'User ID': value('The user ID, for example U012ABCDEF.', [flag('include_locale', 'Include Locale', 'Add the person\'s language.')]),
            'Alias': value('The display name or full name.', [HOW]), 'Username': value('The user name.', [HOW])})]),
    'create_group': ('Create User Group', 'Creates a user group. Needs a paid Slack plan.', 'miscellaneous', ['usergroups.create'], [
        field('group_name', 'Name', 'text', 'Name of the user group.', True), field('description', 'Description', 'text', '(Optional) What the group is for.'),
        field('handle', 'Handle', 'text', '(Optional) What people type after @ to mention it.'),
        field('channels', 'Default Channels', 'text', '(Optional) Names or IDs of channels its members join, separated by commas.'), COUNT, TEAM]),
    'get_user_groups': ('Get User Groups', 'Returns the user groups of the workspace.', 'investigation', ['usergroups.list'], [
        COUNT, flag('include_disabled', 'Include Disabled', 'Add user groups that are switched off.'), flag('include_users', 'Include Users', 'Add the user IDs of the members.'), TEAM]),
    'get_users_from_group': ('Get Users from User Group', 'Returns the user IDs of the members of a user group.', 'investigation', ['usergroups.users.list'], [group(), flag('include_disabled', 'Include Disabled', 'Accept a user group that is switched off.'), TEAM]),
    'update_users_in_user_group': ('Update Users in User Group', 'Replaces the members of a user group. Whoever is not named is removed.', 'miscellaneous', ['usergroups.users.update'], [group(), people('user_mail_list'), COUNT, TEAM]),
    'upload_file': ('Upload File', 'Uploads a FortiSOAR file or attachment, and shares it in a channel or with a person.', 'miscellaneous', ['files.getUploadURLExternal', 'files.completeUploadExternal'], [
        pick('path', 'File From', ['Attachment ID', 'File IRI'], 'Where the file is in FortiSOAR.', onchange={
            'Attachment ID': [field('value', 'Attachment ID', 'text', 'UUID of the attachment record.', True)],
            'File IRI': [field('value', 'File IRI', 'text', 'Address of the file, for example /api/3/files/<uuid>.', True)]}),
        channel('Where to share it: a channel, or a person\'s email address. Empty: only the app sees the file.', False),
        field('title', 'Title', 'text', '(Optional) Title in Slack. Empty: the file name.'), field('file_name', 'File Name', 'text', '(Optional) Another name for the file.'),
        field('comment', 'Comment', 'textarea', '(Optional) Message shown with the file.'), THREAD]),
    'get_file_info': ('Get File Information', 'Returns the details of a file.', 'investigation', ['files.info'], [FILE_ID]),
    'delete_file': ('Delete File', 'Deletes a file the app has uploaded.', 'miscellaneous', ['files.delete'], [FILE_ID]),
    'call_api': ('Call Any Slack Method', 'Calls a Slack Web API method that has no operation of its own.', 'miscellaneous', [], [
        field('method', 'Method', 'text', 'Name of the method in Slack\'s documentation.', True, placeholder='team.info'),
        field('arguments', 'Arguments', 'json', '(Optional) Its arguments as a JSON object, without the token.')]),
    'set_approval_channel': ('Use for Manual Inputs', 'Chooses the connector FortiSOAR uses when a Manual Input step goes to Slack. Run it once after installing. It changes a setting of FortiSOAR, for all playbooks.', 'miscellaneous', [], [
        pick('use', 'Use', ['Slack v2', "FortiSOAR's Slack connector"], 'The connector that posts the form and receives the answer.')]),
    'get_channel_options': ('Get Channel Options', 'Fills the channel lists.', 'investigation', ['conversations.list'], []),
    'get_user_options': ('Get User Options', 'Fills the user lists.', 'investigation', ['users.list'], []),
    'get_group_options': ('Get User Group Options', 'Fills the user group lists.', 'investigation', ['usergroups.list'], []),
}
CONFIGURATION = [
    field('server_url', 'Server URL', 'text', 'Leave it at https://slack.com. Change it only for a stand-in that answers like Slack, such as a mock server. Operations and the bot both use it.', True, value='https://slack.com'),
    field('slack_token', 'Bot Token', 'password', 'Starts with xoxb-. In your Slack app: OAuth & Permissions, Bot User OAuth Token.', True),
    field('verify_ssl', 'Verify SSL', 'checkbox', 'Check the server\'s certificate. Applies to operations, files and the bot.', value=True),
    field('enable_slack_bot', 'Enable Slack Bot', 'checkbox', 'Receive answers to approvals, commands and shortcuts from Slack. FortiSOAR opens the connection, so Slack needs no way in.', value=False, onchange={'true': [
        field('app_token', 'App Token', 'password', 'Starts with xapp-, with the scope connections:write. In your Slack app: Basic Information, App-Level Tokens.', True),
        field('allowed_users', 'Allowed Users', 'text', '(Optional) Who may answer forms and run commands: email addresses, user IDs or user group IDs, separated by commas. Empty: everyone in the workspace.')], 'false': []}),
]
HIDDEN = [name for name in OPERATIONS if name.endswith('_options')]


def info():
    operations = []
    for name, (title, text, category, _, fields) in OPERATIONS.items():
        operations.append({'operation': name, 'title': title, 'description': text, 'category': category, 'annotation': name,
                           'enabled': True, 'visible': name not in HIDDEN, 'parameters': fields,
                           'output_schema': SCHEMAS.get(name, {})})
    return {'name': 'slack-v2', 'label': 'Slack v2', 'version': VERSION,
            'description': 'Sends messages, runs incident channels, manages people, user groups and files in Slack. With the bot enabled, people answer playbook approvals and start playbooks from Slack, and the playbook learns who it was.',
            'publisher': 'Community', 'cs_approved': False, 'cs_compatible': True, 'category': 'Communication',
            'icon_small_name': 'slack-v2_small.png', 'icon_large_name': 'slack-v2_large.png',
            'help_online': 'https://docs.slack.dev/reference/methods', 'configuration': {'fields': CONFIGURATION}, 'operations': operations}


# The narrowest of the scopes Slack accepts. Where the kind of conversation decides, the public channel's comes first.
def scopes(method):
    have = SCOPES[method]
    if method in ('conversations.open', 'conversations.close'):
        return ['im:write', 'mpim:write']
    for public, private in (('channels:write.invites', 'groups:write.invites'), ('channels:write.topic', 'groups:write.topic'),
                            ('channels:history', 'groups:history'), ('channels:read', 'groups:read'), ('channels:manage', 'groups:write')):
        if public in have:
            return [public, private]
    return have


def permissions():
    out = ['# Permissions', '', 'Bot token scopes per operation. Source: the method pages on docs.slack.dev. Where two are listed for a channel, the first',
           'is for public channels and the second for private ones. Not checked one by one against a live workspace.', '',
           '| Operation | Slack method | Scopes | Changes something |', '|---|---|---|---|']
    for name, (title, _, _, methods, _) in OPERATIONS.items():
        if name in HIDDEN:
            continue
        if name == 'set_approval_channel':
            out.append('| %s | none | none, a FortiSOAR setting | yes |' % title)
            continue
        need = list(dict.fromkeys(s for m in methods for s in scopes(m)))
        reads = all(m.split('.')[-1] in ('list', 'info', 'history', 'replies', 'members', 'getPermalink', 'lookupByEmail') for m in methods) and methods
        out.append('| %s | %s | %s | %s |' % (title, ', '.join('`%s`' % m for m in methods) or 'the one you name',
                                             ', '.join('`%s`' % s for s in need) or ('that method\'s' if not methods else 'none'),
                                             'depends' if not methods else 'no' if reads else 'yes'))
    out += ['', 'Names, email addresses and dropdowns are turned into IDs first. That adds `channels:read` (and `groups:read`) for channel names,',
            '`users:read` for people and `users:read.email` for email addresses. With IDs only, those scopes are not needed.', '',
            'The bot needs `chat:write`, `commands`, `app_mentions:read`, `im:history`, `users:read` and `users:read.email`, plus `usergroups:read` when',
            'Allowed Users names a user group. The app-level token needs `connections:write`.', '']
    return '\n'.join(out)


if __name__ == '__main__':
    (ROOT / 'slack-v2/info.json').write_text(json.dumps(info(), indent=2) + '\n', encoding='ascii')
    (ROOT / 'docs/permissions.md').write_text(permissions(), encoding='ascii')
    print(len(OPERATIONS) - len(HIDDEN), 'operations')
