"""One function per operation. Every answer is Slack's own, so its documentation applies to what a playbook reads."""
import json
from datetime import datetime, timezone

from connectors.core.connector import ConnectorError, get_logger

from . import bot, forms, soar
from .client import PICKED, USER_ID, SlackClient, SlackError

logger = get_logger('slack-v2')

KINDS = {'Public Channel': 'public_channel', 'Private Channel': 'private_channel', 'Group messaging': 'mpim',
         'Direct Messages': 'im'}


def _blank(value):
    return value is None or value == '' or value == []


def _list(value):
    if _blank(value):
        return []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [part.strip() for part in str(value).split(',') if part.strip()]


def _limit(value, default=None):
    if _blank(value):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ConnectorError('Limit must be a number, not "%s".' % value)
    if number < 1:
        raise ConnectorError('Limit must be 1 or more.')
    return number


def _json(value, name):
    """A field that holds JSON: given as text, or as the object itself."""
    if _blank(value) or isinstance(value, (dict, list)):
        return value or None
    try:
        return json.loads(value)
    except ValueError as err:
        raise ConnectorError('%s is not valid JSON: %s' % (name, err))


def _blocks(value):
    value = _json(value, 'Blocks')
    if isinstance(value, dict):  # what the Block Kit Builder copies
        value = value.get('blocks', [value])
    return value


def _time(value, name):
    """A date and time, or a Slack timestamp, as a Slack timestamp."""
    if _blank(value):
        return None
    try:
        float(value)
        return str(value)
    except (TypeError, ValueError):
        pass
    try:
        moment = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        raise ConnectorError('%s is not a date: "%s".' % (name, value))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return '%.6f' % moment.timestamp()


def _ts(params, name='timestamp'):
    value = str(params.get(name) or '').strip()
    if not value or value == 'None':
        return None
    return value


def _target(slack, params):
    """Where a message goes: a person's address wins over the channel, as the field's help says."""
    if not _blank(params.get('email_id')):
        return slack.user(params['email_id'])
    channel = str(params.get('channel') or '').strip()
    if not channel:
        raise ConnectorError('Give a Channel or an Email ID.')
    picked = PICKED.search(channel)
    channel = picked.group(1) if picked else channel
    if '@' in channel or USER_ID.match(channel):
        return slack.user(channel)
    return slack.conversation(channel)


def _matches(text, wanted, how):
    text, wanted = (text or '').lower(), str(wanted or '').strip().lstrip('#@').lower()
    return {'Contains': wanted in text, 'Starts With': text.startswith(wanted),
            'Ends With': text.endswith(wanted)}.get(how, text == wanted)


# Messages

def send_message(config, params):
    slack = SlackClient(config)
    return slack.call('chat.postMessage', channel=_target(slack, params), text=params.get('message'),
                      blocks=_blocks(params.get('blocks')), attachments=_json(params.get('attachments'), 'Attachments'),
                      thread_ts=_ts(params, 'thread_ts'), reply_broadcast=params.get('reply_broadcast') or None)


def send_ephemeral_message(config, params):
    slack = SlackClient(config)
    return slack.call('chat.postEphemeral', channel=slack.conversation(params.get('channel')),
                      user=slack.user(params.get('user')), text=params.get('message'),
                      blocks=_blocks(params.get('blocks')), thread_ts=_ts(params, 'thread_ts'))


def update_message(config, params):
    slack = SlackClient(config)
    return slack.call('chat.update', channel=slack.conversation(params.get('channel'), direct=True), ts=_ts(params),
                      text=params.get('message'), blocks=_blocks(params.get('blocks')))


def delete_message(config, params):
    slack = SlackClient(config)
    return slack.call('chat.delete', channel=slack.conversation(params.get('channel'), direct=True), ts=_ts(params))


def get_message_link(config, params):
    slack = SlackClient(config)
    return slack.call('chat.getPermalink', channel=slack.conversation(params.get('channel'), direct=True),
                      message_ts=_ts(params))


def send_input(config, params):
    """What FortiSOAR calls for a manual input that goes to Slack."""
    form = _json(params.get('input'), 'Input')
    if not isinstance(form, dict):
        raise ConnectorError('Input is empty. FortiSOAR fills it in when a Manual Input step uses the Slack channel.')
    slack = SlackClient(config)
    owner = form.get('owner_details') or {}
    context = (form.get('input') or {}).get('bot_context') or {}
    context = context if isinstance(context, dict) else {}
    people = _list(owner.get('externalRecipients')) or _list(owner.get('emailRecipients'))
    thread = None
    if not people:
        place = context.get('channel_id') or context.get('user_id')
        if not place:
            raise ConnectorError('The manual input names no recipient. Give an email address or a channel in the step.')
        people, thread = [place], context.get('ts') or None
    try:
        blocks, text = forms.to_blocks(form, soar.look_up)
    except ValueError as err:
        raise ConnectorError(str(err))
    if params.get('confirm_inputs'):
        for button in blocks[-1]['elements']:
            button['confirm'] = {'title': {'type': 'plain_text', 'text': 'Are you sure?'},
                                 'text': {'type': 'plain_text', 'text': 'FortiSOAR goes on with your answer at once.'},
                                 'confirm': {'type': 'plain_text', 'text': 'Send'},
                                 'deny': {'type': 'plain_text', 'text': 'Back'}}
    sent = [slack.call('chat.postMessage', channel=_target(slack, {'channel': one}), text=text, blocks=blocks,
                       thread_ts=thread) for one in people]
    return {'ok': True, 'messages': [{'channel': m['channel'], 'ts': m['ts']} for m in sent]}


def get_message_history(config, params):
    slack = SlackClient(config)
    return slack.pages('conversations.history', 'messages', limit=_limit(params.get('limit'), 100),
                       cursor=params.get('cursor'), channel=slack.conversation(params.get('channel'), direct=True),
                       inclusive=params.get('inclusive'), oldest=_time(params.get('oldest'), 'Oldest'),
                       latest=_time(params.get('latest'), 'Latest'))


def get_conversations_replies(config, params):
    slack = SlackClient(config)
    return slack.pages('conversations.replies', 'messages', limit=_limit(params.get('limit'), 100),
                       cursor=params.get('cursor'), channel=slack.conversation(params.get('channel'), direct=True),
                       ts=_ts(params, 'ts'), inclusive=params.get('inclusive'),
                       include_all_metadata=params.get('include_all_metadata'),
                       oldest=_time(params.get('oldest'), 'Oldest'), latest=_time(params.get('latest'), 'Latest'))


def _reaction(method):
    def run(config, params):
        slack = SlackClient(config)
        return slack.call(method, channel=slack.conversation(params.get('channel'), direct=True), timestamp=_ts(params),
                          name=str(params.get('name') or '').strip(': '))
    return run


def _pin(method):
    def run(config, params):
        slack = SlackClient(config)
        return slack.call(method, channel=slack.conversation(params.get('channel'), direct=True), timestamp=_ts(params))
    return run


def get_pinned_items(config, params):
    slack = SlackClient(config)
    return slack.call('pins.list', channel=slack.conversation(params.get('channel'), direct=True))


def get_emojis(config, params):
    return SlackClient(config).call('emoji.list', include_categories=params.get('include_categories'))


# Channels

def create_channel(config, params):
    name = str(params.get('name') or '').strip().lstrip('#')
    return SlackClient(config).call('conversations.create', name=name, is_private=params.get('is_private'))


def create_multi_person_direct_message(config, params):
    slack = SlackClient(config)
    if params.get('create_by') == 'Channels':
        return slack.call('conversations.open', channel=slack.conversation(params.get('channel')), return_im=True)
    people = [slack.user(one) for one in _list(params.get('user_mail_list'))]
    if not people:
        raise ConnectorError('Give at least one user.')
    return slack.call('conversations.open', users=','.join(people), return_im=True)


def list_channels(config, params):
    kinds = [KINDS.get(kind, kind) for kind in _list(params.get('types'))] or ['public_channel']
    return SlackClient(config).pages('conversations.list', 'channels', limit=_limit(params.get('limit')),
                                     cursor=params.get('cursor'), types=','.join(kinds),
                                     exclude_archived=params.get('exclude_archived'))


def search_channel(config, params):
    slack, out = SlackClient(config), []
    for kind in ('public_channel', 'private_channel'):
        try:
            out += slack.pages('conversations.list', 'channels', types=kind)['channels']
        except SlackError as err:
            if err.code != 'missing_scope' or kind == 'public_channel':
                raise
    found = [c for c in out if _matches(c.get('name'), params.get('search_name'), params.get('search_type'))]
    return {'ok': True, 'channels': found, 'count': len(found)}


def get_channel_info(config, params):
    slack = SlackClient(config)
    return slack.call('conversations.info', channel=slack.conversation(params.get('channel'), direct=True),
                      include_locale=params.get('include_locale'), include_num_members=params.get('include_num_members'))


def get_channel_members(config, params):
    slack = SlackClient(config)
    return slack.pages('conversations.members', 'members', limit=_limit(params.get('limit')),
                       cursor=params.get('cursor'), channel=slack.conversation(params.get('channel'), direct=True))


def rename_channel(config, params):
    slack = SlackClient(config)
    return slack.call('conversations.rename', channel=slack.conversation(params.get('channel')),
                      name=str(params.get('name') or '').strip().lstrip('#'))


def _about(method, field):
    def run(config, params):
        slack = SlackClient(config)
        # An empty text clears it, so it is sent as a space, which Slack trims.
        return slack.call(method, channel=slack.conversation(params.get('channel')), **{field: params.get(field) or ' '})
    return run


def invite_user_to_channel(config, params):
    slack = SlackClient(config)
    people = [slack.user(one) for one in _list(params.get('users'))]
    if not people:
        raise ConnectorError('Give at least one user.')
    return slack.call('conversations.invite', channel=slack.conversation(params.get('channel')), users=','.join(people))


def remove_user_from_channel(config, params):
    slack = SlackClient(config)
    return slack.call('conversations.kick', channel=slack.conversation(params.get('channel')),
                      user=slack.user(params.get('user')))


def _channel(method, direct=False):
    def run(config, params):
        slack = SlackClient(config)
        return slack.call(method, channel=slack.conversation(params.get('channel'), direct=direct))
    return run


# People and groups

def list_users(config, params):
    return SlackClient(config).pages('users.list', 'members', limit=_limit(params.get('limit')),
                                     cursor=params.get('cursor'))


def get_user(config, params):
    slack, by, value = SlackClient(config), params.get('search_by'), str(params.get('value') or '').strip()
    if not value:
        raise ConnectorError('Give a value to search for.')
    if by == 'Email':
        return slack.call('users.lookupByEmail', email=value)
    if by == 'User ID':
        return slack.call('users.info', user=slack.user(value), include_locale=params.get('include_locale'))
    if by not in ('Alias', 'Username'):
        raise ConnectorError('Search By must be Email, Alias, Username or User ID.')
    found = []
    for person in slack.pages('users.list', 'members')['members']:
        profile = person.get('profile') or {}
        names = ([profile.get('display_name'), profile.get('real_name')] if by == 'Alias' else [person.get('name')])
        if any(_matches(name, value, params.get('search_type')) for name in names if name):
            found.append(person)
    return {'ok': True, 'members': found, 'count': len(found)}


def create_group(config, params):
    slack = SlackClient(config)
    channels = ','.join(slack.conversation(one) for one in _list(params.get('channels')))
    return slack.call('usergroups.create', name=params.get('group_name'), handle=params.get('handle'),
                      description=params.get('description'), channels=channels, team_id=params.get('team_id'),
                      include_count=params.get('include_count'))


def get_user_groups(config, params):
    return SlackClient(config).call('usergroups.list', team_id=params.get('team_id'), **{
        name: params.get(name) for name in ('include_count', 'include_disabled', 'include_users')})


def get_users_from_group(config, params):
    slack = SlackClient(config)
    return slack.call('usergroups.users.list', usergroup=slack.group(params.get('usergroup')),
                      include_disabled=params.get('include_disabled'), team_id=params.get('team_id'))


def update_users_in_user_group(config, params):
    slack = SlackClient(config)
    people = [slack.user(one) for one in _list(params.get('user_mail_list'))]
    if not people:
        raise ConnectorError('Slack does not allow an empty user group. Give at least one user.')
    return slack.call('usergroups.users.update', usergroup=slack.group(params.get('usergroup')), users=','.join(people),
                      include_count=params.get('include_count'), team_id=params.get('team_id'))


# Files

def upload_file(config, params):
    slack, source = SlackClient(config), str(params.get('value') or '').strip()
    if not source:
        raise ConnectorError('Give the file.')
    if params.get('path') == 'Attachment ID' and not source.startswith('/api/3/'):
        source = '/api/3/attachments/' + source
    channel = None if _blank(params.get('channel')) else slack.conversation(params['channel'], direct=True)
    name, content = soar.file_of(source)
    name = params.get('file_name') or name
    if not content:
        raise ConnectorError('The file "%s" is empty. Slack does not take empty files.' % name)
    place = slack.call('files.getUploadURLExternal', filename=name, length=len(content))
    answer = slack.send('POST', place['upload_url'], data=content, headers={'Content-Type': 'application/octet-stream'})
    if answer.status_code != 200:
        raise ConnectorError('Slack did not take the file (HTTP %s).' % answer.status_code)
    done = slack.call('files.completeUploadExternal', channel_id=channel, thread_ts=_ts(params, 'thread_ts'),
                      initial_comment=params.get('comment'),
                      files=[{'id': place['file_id'], 'title': params.get('title') or name}])
    files = done.get('files') or [{}]
    return dict(done, file=files[0])


def get_file_info(config, params):
    return SlackClient(config).call('files.info', file=params.get('file_id'))


def delete_file(config, params):
    return SlackClient(config).call('files.delete', file=params.get('file_id'))


# Anything else

def call_api(config, params):
    method = str(params.get('method') or '').strip()
    if not method.replace('.', '').isalnum():
        raise ConnectorError('"%s" is not a Slack method. Write it as in Slack\'s documentation, like "team.info".' % method)
    arguments = _json(params.get('arguments'), 'Arguments') or {}
    if not isinstance(arguments, dict):
        raise ConnectorError('Arguments must be a JSON object.')
    return SlackClient(config).call(method, **{str(k): v for k, v in arguments.items() if k != 'token'})


def set_approval_channel(config, params):
    """Points FortiSOAR's "Slack" notification channels at this connector, or back at FortiSOAR's own."""
    wanted = 'slack' if params.get('use') == "FortiSOAR's Slack connector" else 'slack-v2'
    changed = soar.use_for_slack(wanted, config.get('config_id') if wanted == 'slack-v2' else '')
    return {'ok': True, 'connector': wanted, 'channels': changed}


# Lists behind the dropdowns: "name (id)", which every operation understands

def get_channel_options(config, params):
    slack, out = SlackClient(config), []
    for kind in ('public_channel', 'private_channel'):
        try:
            out += slack.pages('conversations.list', 'channels', types=kind, exclude_archived=True)['channels']
        except SlackError as err:
            if err.code != 'missing_scope':
                raise
    return sorted('#%s (%s)' % (c.get('name'), c['id']) for c in out)


def get_user_options(config, params):
    people = SlackClient(config).pages('users.list', 'members')['members']
    return sorted('%s (%s)' % ((p.get('profile') or {}).get('real_name') or p.get('name'), p['id'])
                  for p in people if not p.get('deleted') and not p.get('is_bot') and p['id'] != 'USLACKBOT')


def get_group_options(config, params):
    groups = SlackClient(config).call('usergroups.list').get('usergroups') or []
    return sorted('@%s (%s)' % (g.get('handle') or g.get('name'), g['id']) for g in groups)


def check_health(config):
    SlackClient(config).call('auth.test')
    if config.get('enable_slack_bot'):
        if not str(config.get('app_token') or '').startswith('xapp-'):
            raise ConnectorError('The bot needs an App Token. It starts with xapp-.')
        trouble = bot.problem(config)
        if trouble:
            raise ConnectorError('Operations work, but the bot does not listen. %s' % trouble)
    return True


OPERATIONS = {
    'send_message': send_message,
    'send_input': send_input,
    'send_ephemeral_message': send_ephemeral_message,
    'update_message': update_message,
    'delete_message': delete_message,
    'get_message_link': get_message_link,
    'get_message_history': get_message_history,
    'get_conversations_replies': get_conversations_replies,
    'add_reactions': _reaction('reactions.add'),
    'remove_reaction': _reaction('reactions.remove'),
    'pin_message': _pin('pins.add'),
    'unpin_message': _pin('pins.remove'),
    'get_pinned_items': get_pinned_items,
    'get_emojis': get_emojis,
    'create_channel': create_channel,
    'create_multi_person_direct_message': create_multi_person_direct_message,
    'list_channels': list_channels,
    'search_channel': search_channel,
    'get_channel_info': get_channel_info,
    'get_channel_members': get_channel_members,
    'rename_channel': rename_channel,
    'set_channel_topic': _about('conversations.setTopic', 'topic'),
    'set_channel_purpose': _about('conversations.setPurpose', 'purpose'),
    'invite_user_to_channel': invite_user_to_channel,
    'remove_user_from_channel': remove_user_from_channel,
    'join_channel': _channel('conversations.join'),
    'leave_channel': _channel('conversations.leave'),
    'archive_channel': _channel('conversations.archive'),
    'unarchive_channel': _channel('conversations.unarchive'),
    'close_channel': _channel('conversations.close', direct=True),
    'list_users': list_users,
    'get_user': get_user,
    'create_group': create_group,
    'get_user_groups': get_user_groups,
    'get_users_from_group': get_users_from_group,
    'update_users_in_user_group': update_users_in_user_group,
    'upload_file': upload_file,
    'get_file_info': get_file_info,
    'delete_file': delete_file,
    'call_api': call_api,
    'set_approval_channel': set_approval_channel,
    'get_channel_options': get_channel_options,
    'get_user_options': get_user_options,
    'get_group_options': get_group_options,
}
