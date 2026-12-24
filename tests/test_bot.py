"""The bot's own process, started the way FortiSOAR starts it, on a real Socket Mode connection to the mock."""
import json
import os
import signal
import time

import pytest

from conftest import part

FORM = {'id': 7, 'step_id': 9, 'workflow': 42, 'owner_details': {'externalRecipients': '#soc-alerts'}, 'input': {'schema': {
    'title': 'Isolate <b>wks-bbrooks</b>?', 'description': '<p>Word started <b>PowerShell</b>.</p><ul><li>one</li></ul><a href="https://example.com/a?b=1">Alert</a>',
    'inputVariables': [
        {'name': 'reason', 'label': 'Reason', 'formType': 'textarea', 'required': True},
        {'name': 'how_long', 'label': 'How long', 'formType': 'dynamicList', 'options': ['1 day', '7 days'], 'defaultValue': '1 day'},
        {'name': 'severity', 'label': 'Severity', 'formType': 'picklist', 'type': 'picklists', 'dataSource': {'query': {'filters': [{'field': 'listName__name', 'value': 'Severity'}]}}},
        {'name': 'owner', 'label': 'Owner', 'formType': 'lookup', 'type': 'people'},
        {'name': 'hosts', 'label': 'Hosts', 'formType': 'integer'},
        {'name': 'mail', 'label': 'Tell', 'formType': 'email'},
        {'name': 'until', 'label': 'Until', 'formType': 'datetime'},
        {'name': 'day', 'label': 'Day', 'formType': 'date'},
        {'name': 'sure', 'label': 'Close the alert', 'formType': 'checkbox'}]}},
    'response_mapping': {'options': [{'option': 'Isolate', 'primary': True, 'step_iri': '/api/3/workflow_steps/yes'},
                                     {'option': 'Leave it', 'step_iri': '/api/3/workflow_steps/no'}]}}


def until(what, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        found = what()
        if found:
            return found
        time.sleep(0.05)
    raise AssertionError('did not happen in time')


class World(object):
    def __init__(self, config, calls):
        import requests
        self.config, self.calls, self.http = config, calls, requests
        self.server = config['server_url']
        self.slack = part('client').SlackClient(config)
        self.ops = part('operations').OPERATIONS
        self.alice = self.slack.user('alice.adams@contoso.example')
        self.room = self.slack.conversation('#soc-alerts')

    def act(self, what, who=None, **body):
        answer = self.http.post('%s/__mock/%s' % (self.server, what), json=body, headers={
            'x-mock-user': who or self.alice, 'authorization': 'Bearer xoxb-mock'}, timeout=20)
        return answer.json()

    def say(self, channel, text):
        return self.http.post(self.server + '/api/chat.postMessage', json={'channel': channel, 'text': text}, headers={
            'authorization': 'Bearer xoxp-' + self.alice}, timeout=20).json()

    def soar(self, part_of_url):
        if not self.calls.exists():
            return []
        rows = [json.loads(line) for line in self.calls.read_text().splitlines()]
        return [r for r in rows if part_of_url in r['url']]

    def messages(self, channel=None):
        return self.ops['get_message_history'](self.config, {'channel': channel or self.room, 'limit': 30})['messages']

    def form(self, **changes):
        sent = self.ops['send_input'](self.config, {'input': dict(FORM, **changes)})['messages'][0]
        return sent

    def message(self, ts):
        return next(m for m in self.messages() if m['ts'] == ts)


@pytest.fixture
def world(config, tmp_path, monkeypatch):
    calls = tmp_path / 'calls'
    monkeypatch.setenv('SOAR_CALLS', str(calls))
    monkeypatch.setenv('TMPDIR', str(tmp_path))
    monkeypatch.setattr('tempfile.tempdir', None)
    config.update(enable_slack_bot=True, app_token='xapp-mock')
    connector = part('connector').SlackV2()
    connector.on_add_config(config, True)
    until(lambda: part('bot').read_state(config['config_id']).get('state') == 'connected')
    assert connector.check_health(config)
    yield World(config, calls)
    part('bot').stop_all()
    assert not part('bot').running(config['config_id'])


def test_an_approval_goes_back_with_who_gave_it(world):
    sent = world.form()
    blocks = world.message(sent['ts'])['blocks']
    assert '*PowerShell*' in json.dumps(blocks) and '<https://example.com/a?b=1|Alert>' in json.dumps(blocks)
    button = blocks[-1]['elements'][0]['action_id']
    values = {'reason': 'C2 traffic', 'how_long': '7 days', 'severity': 'High', 'hosts': '3', 'mail': 'soc@contoso.example',
              'owner': '/api/3/people/3f2b8c1e-0000-4000-8000-000000000001', 'until': 1767225600, 'day': '2026-01-01', 'sure': ['true']}
    assert world.act('press', channel=sent['channel'], ts=sent['ts'], action_id=button, values=values)['status']
    call = until(lambda: world.soar('/wfinput_resume/'))[0]
    assert call['url'] == '/api/wf/api/workflows/42/wfinput_resume/'
    body = call['body']
    assert (body['step_id'], body['manual_input_id'], body['step_iri']) == (9, 7, '/api/3/workflow_steps/yes')
    assert body['input'] == {
        'reason': 'C2 traffic', 'how_long': '7 days', 'severity': 'High', 'hosts': 3, 'mail': 'soc@contoso.example',
        'owner': '/api/3/people/3f2b8c1e-0000-4000-8000-000000000001', 'until': 1767225600, 'day': 1767225600, 'sure': True,
        'slack_user_id': world.alice, 'slack_user_name': 'Alice Adams', 'slack_user_email': 'alice.adams@contoso.example'}
    after = until(lambda: 'by <@' in world.message(sent['ts'])['text'] and world.message(sent['ts']))
    assert not [b for b in after['blocks'] if b['type'] in ('actions', 'input')] and 'C2 traffic' in json.dumps(after['blocks'])


def test_a_required_field_left_empty(world):
    sent = world.form()
    world.act('press', channel=sent['channel'], ts=sent['ts'], action_id='fsr_submit:0', values={})
    time.sleep(1)
    assert not world.soar('/wfinput_resume/') and world.message(sent['ts'])['blocks'][-1]['type'] == 'actions'


def test_an_input_that_is_gone_keeps_its_form(world):
    sent = world.form(workflow=999)
    world.act('press', channel=sent['channel'], ts=sent['ts'], action_id='fsr_submit:1', values={'reason': 'x'})
    until(lambda: world.soar('/workflows/999/'))
    time.sleep(0.5)
    assert world.message(sent['ts'])['blocks'][-1]['type'] == 'actions'


def test_commands_shortcuts_and_the_home_tab(world):
    bot_user = world.slack.call('auth.test')['user_id']
    world.act('command', channel=world.room, text='/fortisoar enrichIP 203.0.113.45')
    first = until(lambda: world.soar('/notrigger/p-1'))[0]['body']['env']
    assert first['indicatorVal'] == '203.0.113.45' and first['bot_context']['user_email'] == 'alice.adams@contoso.example'
    asked = world.say(world.room, '<@%s> createalert' % bot_user)
    second = until(lambda: world.soar('/notrigger/p-2'))[0]['body']['env']
    assert second['bot_context']['ts'] == asked['ts']
    thread = until(lambda: len(world.ops['get_conversations_replies'](world.config, {'channel': world.room, 'ts': asked['ts']})['messages']) > 1
                   and world.ops['get_conversations_replies'](world.config, {'channel': world.room, 'ts': asked['ts']})['messages'])
    assert thread[-1]['text'] == 'Started "Create Alert".'
    ip = world.say(world.room, '198.51.100.7')
    world.act('shortcut', channel=world.room, ts=ip['ts'], callback_id='fsr_enrichIP')
    assert until(lambda: len(world.soar('/notrigger/p-1')) == 2 and world.soar('/notrigger/p-1'))[1]['body']['env']['indicatorVal'] == '198.51.100.7'
    world.act('home')
    talk = world.slack.conversation('alice.adams@contoso.example', direct=True)
    world.say(talk, 'help')
    until(lambda: any('What I can do' in m['text'] for m in world.messages(talk)))
    world.say(talk, 'dance')
    until(lambda: any('I do not know "dance"' in m['text'] for m in world.messages(talk)))


def test_only_the_named_people_may_use_it(world):
    old = part('bot').read_state(world.config['config_id'])['pid']
    changed = dict(world.config, allowed_users='carol.chen@contoso.example')
    part('connector').SlackV2().on_update_config(world.config, changed, True)
    until(lambda: part('bot').read_state(changed['config_id']).get('state') == 'connected'
          and part('bot').read_state(changed['config_id'])['pid'] != old)
    sent = world.form()
    world.act('press', channel=sent['channel'], ts=sent['ts'], action_id='fsr_submit:1', values={'reason': 'x'})
    world.act('command', channel=world.room, text='/fortisoar createAlert')
    time.sleep(1.5)
    assert not world.soar('/wfinput_resume/') and not world.soar('/notrigger/')
    world.act('press', who=world.slack.user('carol.chen@contoso.example'), channel=sent['channel'], ts=sent['ts'],
              action_id='fsr_submit:1', values={'reason': 'x'})
    until(lambda: world.soar('/wfinput_resume/'))


def test_the_process(world):
    bot, one = part('bot'), world.config
    pid = bot.read_state(one['config_id'])['pid']
    part('connector').SlackV2().on_app_start({'a': one}, True)
    assert bot.read_state(one['config_id'])['pid'] == pid  # already running with these settings
    os.kill(pid, signal.SIGKILL)
    until(lambda: not bot.running(one['config_id']))
    assert part('connector').SlackV2().check_health(one)  # starts it again
    assert bot.read_state(one['config_id'])['pid'] != pid and bot.running(one['config_id'])
    part('connector').SlackV2().on_delete_config(one)
    assert not bot.running(one['config_id'])


def test_no_secret_on_the_command_line_or_disk(world, tmp_path):
    import subprocess
    pid = part('bot').read_state(world.config['config_id'])['pid']
    assert 'mock' not in subprocess.check_output(['ps', '-o', 'args=', '-p', str(pid)]).decode().split('run_bot.py')[1]
    for path in tmp_path.rglob('*'):
        if path.is_file():
            assert b'xapp-mock' not in path.read_bytes() and b'xoxb-mock' not in path.read_bytes()


def test_the_health_check_says_why_the_bot_is_deaf(world, monkeypatch):
    bot, broken = part('bot'), dict(world.config, app_token='xapp', config_id='broken')
    bot.start(broken, wait=3)
    until(lambda: bot.read_state('broken').get('state') == 'failed')
    assert 'xapp-' in bot.problem(broken)
