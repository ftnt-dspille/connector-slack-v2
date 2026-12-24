"""The bot: one Socket Mode connection to Slack. It answers approvals, runs playbooks and shows help."""
import json
import logging
import logging.handlers
import os
import re
import signal
import ssl
import sys
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import websocket
from connectors.core.connector import ConnectorError

from . import bot, forms, soar
from .client import GROUP_ID, SlackClient, SlackError, verifies

logger = logging.getLogger('slack-v2')

LOG_FOLDER = '/var/log/cyops/cyops-integrations'
SILENCE = 60          # seconds without a word from Slack before we ask whether it is still there
LONGEST_PAUSE = 60
GIVE_UP = {'invalid_auth', 'not_authed', 'token_revoked', 'account_inactive', 'not_allowed_token_type'}
NOT_ALLOWED = 'You are not allowed to use this FortiSOAR app. Ask your FortiSOAR administrator.'
GONE = 'This request was answered already, or its playbook is no longer waiting.'
MENTION = re.compile(r'<@[UW][A-Z0-9]+>')


def set_up_log():
    form = logging.Formatter('%(asctime)s %(levelname)s %(process)d %(message)s')
    try:
        handler = logging.handlers.RotatingFileHandler(os.path.join(LOG_FOLDER, 'slack-v2-bot.log'),
                                                       maxBytes=5000000, backupCount=2)
    except OSError:
        handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(form)
    logger.handlers[:] = [handler]
    logger.propagate = False
    logger.setLevel(logging.INFO)


class Bot(object):
    def __init__(self, config):
        self.config = config
        self.id = config.get('config_id')
        self.slack = SlackClient(config)
        self.app = SlackClient(config, 'app_token')
        self.mark = bot.mark(config)
        self.ended = threading.Event()
        self.workers = ThreadPoolExecutor(max_workers=8)
        self.seen = OrderedDict()
        self.people = {}

    def state(self, state, error=''):
        bot.write_state(self.id, state=state, error=error, mark=self.mark)

    # The connection

    def run(self):
        pause = 1
        self.state('starting')
        while not self.ended.is_set():
            began = time.time()
            try:
                self.listen()
                if time.time() - began > 10:  # the usual hourly renewal; a refusal at once is waited out below
                    pause = 1
                    continue
            except SlackError as err:
                logger.error('%s', err)
                self.state('failed', str(err))
                if err.code in GIVE_UP:
                    pause = LONGEST_PAUSE
            except Exception as err:
                logger.warning('Connection lost: %s: %s', type(err).__name__, err)
                reason = str(err) if isinstance(err, ConnectorError) else type(err).__name__
                self.state('failed', 'The bot cannot reach Slack: %s' % reason)
            self.ended.wait(pause)
            pause = min(pause * 2, LONGEST_PAUSE)
        self.workers.shutdown(wait=True)

    def listen(self):
        """One connection, until Slack asks for a new one."""
        url = self.app.call('apps.connections.open')['url']
        options = None if verifies(self.config) else {'cert_reqs': ssl.CERT_NONE, 'check_hostname': False}
        socket = websocket.create_connection(url, timeout=30, sslopt=options)
        socket.settimeout(1)
        heard, asked = time.time(), False
        try:
            while not self.ended.is_set():
                if not os.path.exists(os.path.join(bot.HERE, 'info.json')):
                    logger.info('The connector was removed or upgraded')
                    self.ended.set()
                    return
                try:
                    kind, frame = socket.recv_data(control_frame=True)
                except websocket.WebSocketTimeoutException:
                    quiet = time.time() - heard
                    if quiet > 2 * SILENCE:
                        raise websocket.WebSocketConnectionClosedException('no answer to a ping')
                    if quiet > SILENCE and not asked:
                        socket.ping()
                        asked = True
                    continue
                heard, asked = time.time(), False
                if kind == websocket.ABNF.OPCODE_CLOSE:
                    raise websocket.WebSocketConnectionClosedException('closed by Slack')
                if kind == websocket.ABNF.OPCODE_TEXT and not self.take(socket, json.loads(frame)):
                    return
        finally:
            socket.close()

    def take(self, socket, message):
        """Acknowledge at once (Slack waits three seconds), then work on it. False: open a new connection."""
        kind = message.get('type')
        if kind == 'hello':
            logger.info('Connected to %s', self.slack.server)
            self.state('connected')
        elif kind == 'disconnect':
            logger.info('Slack asks for a new connection (%s)', message.get('reason'))
            return False
        elif message.get('envelope_id'):
            socket.send(json.dumps({'envelope_id': message['envelope_id']}))
            payload = message.get('payload') or {}
            key = payload.get('event_id') or message['envelope_id']
            if key not in self.seen:
                self.seen[key] = True
                while len(self.seen) > 1000:
                    self.seen.popitem(last=False)
                self.workers.submit(self.work, kind, payload)
        return True

    def work(self, kind, payload):
        try:
            if kind == 'interactive':
                self.interactive(payload)
            elif kind == 'slash_commands':
                self.slash(payload)
            elif kind == 'events_api':
                self.event(payload.get('event') or {})
        except Exception:
            logger.exception('Could not handle %s', kind)

    # Who is talking

    def person(self, user_id):
        if user_id not in self.people:
            try:
                user = self.slack.call('users.info', user=user_id)['user']
            except Exception as err:
                logger.warning('Who is %s: %s', user_id, err)
                return {'id': user_id, 'name': '', 'email': ''}
            profile = user.get('profile') or {}
            self.people[user_id] = {'id': user_id, 'email': profile.get('email') or '',
                                    'name': profile.get('real_name') or user.get('real_name') or user.get('name') or ''}
        return self.people[user_id]

    def allowed(self, person):
        """Nobody is shut out unless "Allowed Users" names somebody. An unreadable list lets nobody in."""
        names = [n.strip() for n in re.split(r'[,\n]', str(self.config.get('allowed_users') or '')) if n.strip()]
        if not names:
            return True
        if person['id'] in names or (person['email'] and person['email'].lower() in [n.lower() for n in names]):
            return True
        for group in names:
            if GROUP_ID.match(group):
                try:
                    if person['id'] in self.slack.call('usergroups.users.list', usergroup=group).get('users', []):
                        return True
                except Exception as err:
                    logger.error('Cannot read the user group %s: %s', group, err)
        return False

    def respond(self, url, **body):
        answer = self.slack.send('POST', url, json=body)
        if answer.status_code >= 300:
            logger.warning('Slack did not take an answer: HTTP %s', answer.status_code)

    # Buttons and shortcuts

    def interactive(self, payload):
        person = self.person((payload.get('user') or {}).get('id', ''))
        kind = payload.get('type')
        if kind == 'block_actions' and forms.is_answer(payload):
            self.answer(payload, person)
        elif kind in ('shortcut', 'message_action'):
            place = (payload.get('channel') or {}).get('id', '')
            message = payload.get('message') or {}
            context = self.context(person, place, message.get('thread_ts') or message.get('ts') or '')
            context['message'] = message.get('text', '')
            name = re.sub('^fsr_', '', payload.get('callback_id', ''))
            self.command('%s %s' % (name, message.get('text', '')), person, context,
                         self.teller(person, place))

    def answer(self, payload, person):
        url = payload.get('response_url')

        def whisper(text):
            self.respond(url, response_type='ephemeral', replace_original=False, text=text)
        if not self.allowed(person):
            return whisper(NOT_ALLOWED)
        answer = forms.read_answer(payload)
        if answer['missing']:
            return whisper('Please fill in: %s' % ', '.join(answer['missing']))
        try:
            soar.resume(answer, person)
        except Exception as err:
            logger.warning('Playbook run %s was not resumed: %s', answer['workflow'], err)
            if 'already been resumed' in str(err) or 'no longer active' in str(err):
                return whisper(GONE)
            return whisper('FortiSOAR did not take the answer. Try again, or tell your administrator.')
        logger.info('Playbook run %s resumed by %s with "%s"', answer['workflow'], person['id'], answer['button'])
        old = (payload.get('message') or {}).get('blocks') or []
        keep = [b for b in old if b.get('type') in ('header', 'section')]
        lines = []
        for block in old:
            name = (block.get('element') or {}).get('action_id')
            value = answer['values'].get(name)
            if block.get('type') == 'input' and value not in (None, '', []):
                shown = ', '.join(map(str, value)) if isinstance(value, list) else str(value)
                lines.append('*%s:* %s' % (block['label']['text'], forms.cut(shown, 200)))
        if lines:
            keep.append({'type': 'section', 'text': {'type': 'mrkdwn', 'text': forms.cut('\n'.join(lines), 2900)}})
        note = '*%s* by <@%s>' % (answer['button'], person['id'])
        keep.append({'type': 'context', 'elements': [{'type': 'mrkdwn', 'text': note}]})
        self.respond(url, replace_original=True, text=note, blocks=keep)

    # Commands

    @staticmethod
    def context(person, channel, ts):
        return {'source': 'Slack', 'channel_id': channel, 'ts': ts, 'user_id': person['id'],
                'user_name': person['name'], 'user_email': person['email']}

    def teller(self, person, channel, thread=None):
        """How to answer someone who has no response_url: in the thread, or in a direct message."""
        def tell(text):
            self.slack.call('chat.postMessage', channel=channel or person['id'], text=text, thread_ts=thread)
        return tell

    def slash(self, payload):
        person = self.person(payload.get('user_id', ''))
        context = self.context(person, payload.get('channel_id', ''), '')

        def tell(text):
            self.respond(payload['response_url'], response_type='ephemeral', text=text)
        self.command(payload.get('text', ''), person, context, tell)

    def event(self, event):
        kind = event.get('type')
        if kind == 'app_home_opened' and event.get('tab') == 'home':
            return self.home(event['user'])
        direct = kind == 'message' and event.get('channel_type') == 'im'
        if not (kind == 'app_mention' or direct) or event.get('bot_id') or event.get('subtype') or not event.get('user'):
            return None
        person = self.person(event['user'])
        thread = event.get('thread_ts') or (None if direct else event.get('ts'))
        context = self.context(person, event.get('channel', ''), thread or '')
        return self.command(MENTION.sub('', event.get('text', '')), person, context,
                            self.teller(person, event.get('channel'), thread))

    def command(self, text, person, context, tell):
        words = text.strip().split(None, 1)
        name, rest = (words[0].lower() if words else 'help'), (words[1].strip() if len(words) > 1 else '')
        if name == 'invokeplaybook' and rest:
            name, _, rest = rest.partition(' ')
            name, rest = name.lower(), rest.strip()
        if not self.allowed(person):
            return tell(NOT_ALLOWED)
        try:
            known = soar.commands()
        except Exception as err:
            logger.error('Cannot list the bot playbooks: %s', err)
            return tell('FortiSOAR did not answer. Try again in a moment.')
        if name in ('help', 'availablecommands'):
            return tell(self.help(known))
        if name not in known:
            return tell('I do not know "%s".\n%s' % (forms.cut(name, 60), self.help(known)))
        playbook = known[name]
        try:
            soar.start(playbook, rest, dict(context, command=name, text=rest))
        except Exception as err:
            logger.error('"%s" did not start: %s', playbook['name'], err)
            return tell('"%s" could not be started.' % playbook['name'])
        logger.info('"%s" started by %s', playbook['name'], person['id'])
        return tell('Started "%s".' % playbook['name'])

    @staticmethod
    def help(known):
        if not known:
            return ('No commands yet. Tag an active playbook "%s" and give it one more tag: that tag is its command.'
                    % soar.BOT_TAG)
        lines = ['*What I can do*']
        for command in sorted(known):
            one = known[command]
            lines.append('- `%s%s`  %s' % (one['tag'], ' <%s>' % one['parameters'][0] if one['parameters'] else '',
                                           one['name']))
        return forms.cut('\n'.join(lines), 2900)

    def home(self, user_id):
        person = self.person(user_id)
        text = self.help(soar.commands()) if self.allowed(person) else NOT_ALLOWED
        self.slack.call('views.publish', user_id=user_id, view={'type': 'home', 'blocks': [
            {'type': 'header', 'text': {'type': 'plain_text', 'text': 'FortiSOAR'}},
            {'type': 'section', 'text': {'type': 'mrkdwn', 'text': text}}]})


def main(config):
    set_up_log()
    lock = bot.take_lock(config.get('config_id'))
    if lock is None:
        logger.info('Another process has configuration %s already', config.get('config_id'))
        return
    one = Bot(config)
    signal.signal(signal.SIGTERM, lambda *_: one.ended.set())
    one.run()
    lock.close()
