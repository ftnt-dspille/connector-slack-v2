"""Everything that is sent to Slack goes through SlackClient, for the operations and for the bot alike."""
import json
import re
import time

import requests
from connectors.core.connector import ConnectorError, get_logger

logger = get_logger('slack-v2')

DEFAULT_SERVER = 'https://slack.com'
TIMEOUT = 30
ATTEMPTS = 4
LONGEST_WAIT = 60
PAGE = 200
MOST_PAGES = 200

CONVERSATION_ID = re.compile(r'^[CGD][A-Z0-9]{6,}$')
USER_ID = re.compile(r'^[UW][A-Z0-9]{6,}$')
GROUP_ID = re.compile(r'^S[A-Z0-9]{6,}$')
PICKED = re.compile(r'\(([CGDUWS][A-Z0-9]{6,})\)\s*$')

HINTS = {
    'invalid_auth': 'Check the Bot Token (it starts with xoxb-).',
    'not_authed': 'The Bot Token is empty.',
    'token_revoked': 'The token was revoked. Install the app in Slack again and copy the new token.',
    'account_inactive': 'The app was removed from the workspace. Install it again and copy the new token.',
    'not_allowed_token_type': 'This call needs the other token: xoxb- for operations, xapp- for the bot connection.',
    'channel_not_found': 'No such channel, or it is private and the app is not a member of it.',
    'not_in_channel': 'Invite the app to the channel first (/invite in Slack), or run "Join Channel".',
    'is_archived': 'The channel is archived.',
    'name_taken': 'A channel with this name exists already, maybe an archived one.',
    'invalid_name_specials': 'Channel names hold lowercase letters, digits, hyphens and underscores only.',
    'users_not_found': 'No Slack user has this email address.',
    'user_not_found': 'No such user.',
    'cant_update_message': 'The app can change its own messages only.',
    'cant_delete_message': 'The app can delete its own messages only.',
    'message_not_found': 'No message with this timestamp in this channel.',
    'already_reacted': 'The app has put this reaction on the message already.',
    'invalid_blocks': 'Slack did not accept the blocks. Try them in the Block Kit Builder.',
    'cannot_dm_bot': 'An app cannot write to another app.',
    'messages_tab_disabled': 'Turn on the Messages Tab under App Home in the app settings.',
}


class SlackError(ConnectorError):
    """Slack's refusal. `code` is Slack's own error code."""

    def __init__(self, message, code=''):
        super().__init__(message)
        self.code = code


def server_of(config):
    """https://slack.com, or whatever stands in for it, without a trailing slash or /api."""
    server = (config.get('server_url') or DEFAULT_SERVER).strip().rstrip('/')
    if not server.startswith(('http://', 'https://')):
        server = 'https://' + server
    return server[:-len('/api')] if server.endswith('/api') else server


def verifies(config):
    return config.get('verify_ssl') is not False


def explain(method, body):
    code = str(body.get('error') or 'unknown_error')
    if code == 'invalid_auth' and method == 'apps.connections.open':
        return 'Slack refused the App Token (invalid_auth). It starts with xapp- and needs the scope connections:write.'
    parts = ['Slack refused %s: %s.' % (method, code)]
    if code == 'missing_scope':
        parts.append('The app needs the scope "%s". Add it under OAuth & Permissions, then reinstall the app.'
                     % body.get('needed', '?'))
    elif code in HINTS:
        parts.append(HINTS[code])
    details = body.get('errors') or (body.get('response_metadata') or {}).get('messages')
    if details:
        parts.append(json.dumps(details)[:600])
    return ' '.join(parts)


class SlackClient(object):
    def __init__(self, config, token_field='slack_token'):
        self.server = server_of(config)
        self.token = (config.get(token_field) or '').strip()
        self.verify = verifies(config)

    def send(self, method, url, **kwargs):
        try:
            return requests.request(method, url, timeout=TIMEOUT, verify=self.verify, **kwargs)
        except requests.exceptions.SSLError:
            raise ConnectorError('The certificate of %s is not trusted. Clear "Verify SSL" only for a server you know.'
                                 % self.server)
        except requests.exceptions.RequestException as err:
            raise ConnectorError('Cannot reach %s: %s' % (self.server, type(err).__name__))

    def call(self, method, **arguments):
        """One Web API call. Empty arguments are left out; lists and objects are sent as JSON, as Slack wants them."""
        if not self.token:
            raise ConnectorError('The token for %s is missing in the configuration.' % method)
        form = {}
        for key, value in arguments.items():
            if value is None or value == '':
                continue
            if isinstance(value, bool):
                value = 'true' if value else 'false'
            elif isinstance(value, (dict, list)):
                value = json.dumps(value)
            form[key] = value
        for attempt in range(1, ATTEMPTS + 1):
            answer = self.send('POST', '%s/api/%s' % (self.server, method), data=form,
                               headers={'Authorization': 'Bearer ' + self.token})
            if answer.status_code != 429 or attempt == ATTEMPTS:
                break
            try:
                wait = int(answer.headers.get('Retry-After') or 1)
            except ValueError:
                wait = 1
            if wait > LONGEST_WAIT:
                break
            logger.info('Slack asks to wait %s seconds before %s', wait, method)
            time.sleep(wait)
        if answer.status_code == 429:
            raise SlackError('Slack is limiting %s. Try again in %s seconds.'
                             % (method, answer.headers.get('Retry-After', 'a few')), 'ratelimited')
        try:
            body = answer.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise ConnectorError('%s did not answer %s as Slack does (HTTP %s). Check the Server URL.'
                                 % (self.server, method, answer.status_code))
        if not body.get('ok'):
            raise SlackError(explain(method, body), str(body.get('error') or ''))
        return body

    def pages(self, method, key, limit=None, cursor=None, **arguments):
        """Follow the cursor until `limit` rows (None: all of them). The answer holds the rows and the next cursor."""
        rows, body = [], {}
        for _ in range(MOST_PAGES):
            size = PAGE if limit is None else min(PAGE, limit - len(rows))
            body = self.call(method, limit=size, cursor=cursor, **arguments)
            rows.extend(body.get(key) or [])
            cursor = (body.get('response_metadata') or {}).get('next_cursor') or ''
            if not cursor or (limit is not None and len(rows) >= limit):
                break
        return dict(body, **{key: rows, 'response_metadata': {'next_cursor': cursor}})

    # Names to ids. A person writes "#general" or an email address; most methods want the id.

    def conversation(self, value, direct=False):
        """The id of a channel given by id, #name or a picked choice. With `direct`, a person's direct message too."""
        text = str(value or '').strip()
        picked = PICKED.search(text)
        text = picked.group(1) if picked else text
        if not text:
            raise ConnectorError('Give a channel.')
        if CONVERSATION_ID.match(text):
            return text
        if USER_ID.match(text) or ('@' in text[1:] and '.' in text):
            if not direct:
                raise ConnectorError('"%s" is a person. This operation needs a channel.' % text)
            return self.call('conversations.open', users=self.user(text))['channel']['id']
        name = text.lstrip('#').lower()
        for kind in ('public_channel', 'private_channel'):
            try:
                found = self.pages('conversations.list', 'channels', types=kind)['channels']
            except SlackError as err:
                if err.code != 'missing_scope' or kind == 'public_channel':
                    raise
                continue
            for channel in found:
                if channel.get('name', '').lower() == name:
                    return channel['id']
        raise ConnectorError('No channel is called "%s", or it is private and the app is not a member of it.' % name)

    def user(self, value):
        """The id of a person given by id, email address, @name or a picked choice."""
        text = str(value or '').strip()
        picked = PICKED.search(text)
        text = picked.group(1) if picked else text
        if not text:
            raise ConnectorError('Give a user.')
        if USER_ID.match(text):
            return text
        if '@' in text[1:]:
            return self.call('users.lookupByEmail', email=text)['user']['id']
        name = text.lstrip('@').lower()
        for person in self.pages('users.list', 'members')['members']:
            profile = person.get('profile') or {}
            if name in (person.get('name', '').lower(), (profile.get('display_name') or '').lower()):
                return person['id']
        raise ConnectorError('No Slack user is called "%s".' % name)

    def group(self, value):
        """The id of a user group given by id, @handle, name or a picked choice."""
        text = str(value or '').strip()
        picked = PICKED.search(text)
        text = picked.group(1) if picked else text
        if GROUP_ID.match(text):
            return text
        name = text.lstrip('@').lower()
        for group in self.call('usergroups.list', include_disabled=True).get('usergroups') or []:
            if name and name in (group.get('handle', '').lower(), group.get('name', '').lower()):
                return group['id']
        raise ConnectorError('No user group is called "%s".' % name)
