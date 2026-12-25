"""Every operation against a Slack that remembers. SLACK_SCHEMAS=<file> writes the answers' shapes for build_info.py."""
import json
import os

import pytest
from connectors.core.connector import ConnectorError

from conftest import part

SHAPES = {}
MODELS = part('typed.slack').OPERATION_MODELS


def shape(value):
    if isinstance(value, dict):
        return {k: shape(v) for k, v in value.items()}
    if isinstance(value, list):
        merged = {}
        for one in value:
            if not isinstance(one, dict):
                return [shape(one)]
            for k, v in one.items():
                merged[k] = shape(v) if merged.get(k) in (None, '', [], {}) else merged[k]
        return [merged] if merged else []
    return ''


@pytest.fixture
def do(run):
    def call(operation, **params):
        out = run(operation, **params)
        SHAPES[operation] = shape(out)
        if operation in MODELS:
            MODELS[operation].model_validate(out)
        return out
    return call


@pytest.fixture(scope='module', autouse=True)
def keep_shapes():
    yield
    if os.environ.get('SLACK_SCHEMAS'):
        with open(os.environ['SLACK_SCHEMAS'], 'w') as handle:
            json.dump(SHAPES, handle, indent=1, sort_keys=True)


def test_messages(do):
    sent = do('send_message', channel='#soc-alerts', message='Alert 1041')
    ts, place = sent['ts'], sent['channel']
    do('send_message', channel=place, message='Working on it', thread_ts=ts)
    thread = do('get_conversations_replies', channel='soc-alerts', ts=ts)
    assert [m['text'] for m in thread['messages']] == ['Alert 1041', 'Working on it']
    do('update_message', channel=place, timestamp=ts, message='Alert 1041 closed')
    history = do('get_message_history', channel=place, limit=1)
    assert [m['text'] for m in history['messages']] == ['Alert 1041 closed']
    do('add_reactions', channel=place, timestamp=ts, name=':white_check_mark:')
    do('pin_message', channel=place, timestamp=ts)
    assert ts in json.dumps(do('get_pinned_items', channel=place))
    do('unpin_message', channel=place, timestamp=ts)
    do('remove_reaction', channel=place, timestamp=ts, name='white_check_mark')
    assert do('get_message_link', channel=place, timestamp=ts)['permalink'].startswith('http')
    do('delete_message', channel=place, timestamp=do('send_message', channel=place, message='oops')['ts'])
    do('send_ephemeral_message', channel=place, user='carol.chen@contoso.example', message='Only you')
    assert do('get_emojis')['emoji']


def test_a_person_by_address_name_or_picked_choice(run):
    address = 'carol.chen@contoso.example'
    person = run('get_user', search_by='Email', value=address)['user']
    places = {run('send_message', message='hi', **where)['channel'] for where in (
        {'email_id': address}, {'channel': address}, {'channel': person['id']}, {'channel': 'Carol Chen (%s)' % person['id']})}
    assert len(places) == 1 and places.pop().startswith('D')
    assert run('get_message_history', channel=address, limit=2)['messages'][0]['text'] == 'hi'


def test_channels(do):
    made = do('create_channel', name='#incident-2077')['channel']['id']
    do('set_channel_topic', channel='incident-2077', topic='PowerShell on wks-bbrooks')
    do('set_channel_purpose', channel=made, purpose='Response to alert 2077')
    do('invite_user_to_channel', channel=made, users='carol.chen@contoso.example, alice.adams@contoso.example')
    members = do('get_channel_members', channel=made)['members']
    assert len(members) == 3
    do('remove_user_from_channel', channel=made, user='alice.adams@contoso.example')
    assert len(do('get_channel_members', channel=made)['members']) == 2
    assert do('get_channel_info', channel=made, include_num_members=True)['channel']['topic']['value'].startswith('PowerShell')
    do('set_channel_topic', channel=made, topic='')
    do('rename_channel', channel=made, name='incident-2077-closed')
    assert do('search_channel', search_name='2077', search_type='Contains')['count'] == 1
    do('archive_channel', channel=made)
    do('unarchive_channel', channel=made)
    do('leave_channel', channel=made)
    do('join_channel', channel=made)
    assert '#general' in ' '.join(do('get_channel_options'))
    listed = do('list_channels', types=['Public Channel', 'Private Channel'], exclude_archived=True)
    assert made in [c['id'] for c in listed['channels']]
    assert len(do('list_channels', limit=2)['channels']) == 2


def test_people_and_groups(do):
    both = 'carol.chen@contoso.example, alice.adams@contoso.example'
    talk = do('create_multi_person_direct_message', create_by='User Emails', user_mail_list=both)['channel']['id']
    assert do('create_multi_person_direct_message', create_by='Channels', channel=talk)['channel']['id'] == talk
    do('close_channel', channel='carol.chen@contoso.example')
    assert do('list_users')['members']
    found = do('get_user', search_by='Alias', value='carol', search_type='Starts With')
    assert found['count'] == 1
    assert do('get_user', search_by='User ID', value=found['members'][0]['id'])['user']['name']
    do('create_group', group_name='SOC night shift', handle='soc-night', channels='#soc-alerts', include_count=True)
    do('update_users_in_user_group', usergroup='@soc-night', user_mail_list=both)
    assert len(do('get_users_from_group', usergroup='SOC night shift')['users']) == 2
    assert do('get_user_groups', include_users=True)['usergroups']
    assert any('soc-night' in g for g in do('get_group_options')) and do('get_user_options')


def test_files(do, monkeypatch):
    monkeypatch.setattr(part('soar'), 'file_of', lambda iri: ('report.txt', b'case 1041') if iri == '/api/3/attachments/a-1' else None)
    up = do('upload_file', path='Attachment ID', value='a-1', channel='#soc-alerts', title='Report', comment='The report')
    assert do('get_file_info', file_id=up['file']['id'])['file']['title'] == 'Report'
    do('delete_file', file_id=up['file']['id'])
    assert do('call_api', method='team.info')['team']


def test_a_form_reaches_a_person(do):
    form = {'id': 7, 'step_id': 9, 'workflow': 42, 'input': {'schema': {'title': 'Block?', 'inputVariables': []}},
            'owner_details': {'externalRecipients': 'carol.chen@contoso.example, #soc-alerts'},
            'response_mapping': {'options': [{'option': 'Yes', 'step_iri': '/api/3/workflow_steps/1', 'primary': True}]}}
    assert len(do('send_input', input=form, confirm_inputs=True)['messages']) == 2


def test_the_channel_for_manual_inputs(do, config, tmp_path, monkeypatch):
    monkeypatch.setenv('SOAR_CALLS', str(tmp_path / 'calls'))
    assert do('set_approval_channel', use='Slack v2')['channels'] == ['Slack']
    put = json.loads((tmp_path / 'calls').read_text().splitlines()[-1])
    assert put['url'] == '/api/rule/api/channel/c-1/' and put['body']['config'] == {
        'connector': 'slack-v2', 'config': config['config_id'], 'operation': 'send_input'}


def test_every_operation_ran():
    """Runs last: nothing in info.json was left out above."""
    import json as j
    from conftest import ROOT
    names = {o['operation'] for o in j.loads((ROOT / 'slack-v2/info.json').read_text())['operations']}
    assert names == set(part('operations').OPERATIONS)
    assert names - set(MODELS) == {'get_channel_options', 'get_user_options', 'get_group_options'}
    if SHAPES:
        assert names - set(SHAPES) == set()


@pytest.mark.parametrize('operation, params, text', [
    ('send_message', {'message': 'x', 'channel': '#nowhere'}, 'No channel is called "nowhere"'),
    ('send_message', {'message': 'x'}, 'Give a Channel or an Email ID'),
    ('send_message', {'message': 'x', 'channel': '#general', 'blocks': '{'}, 'Blocks is not valid JSON'),
    ('send_message', {'message': 'x', 'channel': '#general', 'blocks': '[{"type": "nope"}]'}, 'invalid_blocks'),
    ('get_user', {'search_by': 'Email', 'value': 'nobody@contoso.example'}, 'No Slack user has this email address'),
    ('create_channel', {'name': 'general'}, 'name_taken'),
    ('rename_channel', {'channel': 'carol.chen@contoso.example', 'name': 'x'}, 'is a person'),
    ('update_users_in_user_group', {'usergroup': '@soc', 'user_mail_list': ''}, 'Give at least one user'),
    ('list_channels', {'limit': 'many'}, 'Limit must be a number'),
    ('call_api', {'method': '../x'}, 'is not a Slack method'),
    ('nonsense', {}, 'Unknown operation')])
def test_refusals_say_what_to_do(run, operation, params, text):
    with pytest.raises(ConnectorError, match=text.replace('.', r'\.')):
        run(operation, **params)


def test_health(run, config):
    connector = part('connector').SlackV2()
    assert connector.check_health(config)
    with pytest.raises(ConnectorError, match='xoxb-'):
        connector.check_health(dict(config, slack_token='wrong'))
    with pytest.raises(ConnectorError, match='Cannot reach'):
        connector.check_health(dict(config, server_url='http://127.0.0.1:9'))
    with pytest.raises(ConnectorError, match='App Token'):
        connector.check_health(dict(config, enable_slack_bot=True))
