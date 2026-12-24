"""What the bot and the forms need from FortiSOAR itself, over the request helper every connector may use."""
import re

from connectors.core.connector import ConnectorError, get_logger

logger = get_logger('slack-v2')

BOT_TAG = 'bot_enabled'
ALL = 2147483647
MOST_RECORDS = 100
NOT_MODULES = {'lookup', 'picklists', 'string', 'integer', 'number', 'boolean', 'array', 'object'}


def ask(url, method='GET', body=None):
    from integrations.crudhub import make_request
    return make_request(url, method, body)


def rows(answer):
    return (answer or {}).get('hydra:member') or []


def resume(answer, person):
    """Hand a form's answer to the waiting playbook, with who gave it."""
    values = dict(answer['values'], slack_user_id=person.get('id', ''), slack_user_name=person.get('name', ''),
                  slack_user_email=person.get('email', ''))
    return ask('/api/wf/api/workflows/%d/wfinput_resume/' % int(answer['workflow']), 'POST', {
        'input': values, 'step_id': answer['step'], 'manual_input_id': answer['manual_input'],
        'step_iri': answer['step_iri']})


def _tags(playbook):
    out = []
    for tag in playbook.get('recordTags') or []:
        text = tag.get('uuid') or tag.get('@id') or '' if isinstance(tag, dict) else str(tag)
        out.append(text.rsplit('/', 1)[-1])
    return out


def commands():
    """{command in lowercase: playbook}: active playbooks tagged bot_enabled, by each of their other tags."""
    found = ask('/api/query/workflows?$limit=500', 'POST', {'logic': 'AND', 'filters': [
        {'field': 'isActive', 'operator': 'eq', 'value': True},
        {'field': 'recordTags', 'operator': 'in', 'value': [BOT_TAG]}]})
    out = {}
    for playbook in rows(found):
        for tag in _tags(playbook):
            if tag.lower() != BOT_TAG:
                out[tag.lower()] = {'name': playbook.get('name'), 'uuid': playbook.get('uuid'), 'tag': tag,
                                    'parameters': playbook.get('parameters') or [],
                                    'description': playbook.get('description') or ''}
    return out


def start(playbook, words, context):
    """Start a playbook. Its first parameter gets everything typed after the command."""
    env = {name: '' for name in playbook['parameters']}
    if playbook['parameters']:
        env[playbook['parameters'][0]] = words
    env['bot_context'] = context
    return ask('/api/triggers/1/notrigger/%s' % playbook['uuid'], 'POST',
               {'_eval_input_params_from_env': True, 'env': env})


def look_up(field):
    """The choices of a picklist or record field as [(shown, value)], or None when they cannot be listed."""
    try:
        if field.get('formType') == 'lookup' or field.get('dataType') == 'lookup':
            module = str(field.get('type') or '')
            if module in NOT_MODULES or not re.match(r'^[a-z][a-z0-9_]*$', module):
                return None
            page = ask('/api/3/%s?$limit=%d' % (module, MOST_RECORDS))
            if (page or {}).get('hydra:totalItems', 0) > MOST_RECORDS:
                return None  # a part of the list would hide the right record
            return [(r.get('name') or r.get('email') or r['@id'], r['@id']) for r in rows(page) if r.get('@id')]
        name = field.get('picklist')
        filters = ((field.get('dataSource') or {}).get('query') or {}).get('filters') or []
        for one in filters:
            if isinstance(one, dict) and one.get('field') == 'listName__name':
                name = one.get('value')
        if not name:
            return None
        lists = {r.get('@id'): r.get('name') for r in rows(ask('/api/3/picklist_names?$limit=%d' % ALL))}
        items = [r for r in rows(ask('/api/3/picklists?$limit=%d' % ALL))
                 if lists.get(r.get('listName')) == name and r.get('itemValue')]
        items.sort(key=lambda r: r.get('orderIndex') or 0)
        return [(r.get('display') or r['itemValue'], r['itemValue']) for r in items]
    except Exception as err:
        logger.warning('No choices for the field %s: %s', field.get('name'), type(err).__name__)
        return None


def use_for_slack(connector, config_id):
    """Which connector FortiSOAR calls for a manual input that goes to Slack. Returns the channels it changed."""
    operations = {'Slack': 'send_input', 'Slack Link Channel': 'send_message'}
    changed = []
    for channel in rows(ask('/api/rule/api/channel/?format=json&limit=100')):
        if channel.get('name') in operations:
            setting = dict(channel.get('config') or {}, connector=connector, config=config_id or '',
                           operation=operations[channel['name']])
            setting.pop('version', None)
            if setting != channel.get('config'):
                ask('/api/rule/api/channel/%s/' % channel['uuid'], 'PUT', dict(channel, config=setting))
                changed.append(channel['name'])
    return changed


def file_of(iri):
    """(name, bytes) of a FortiSOAR file or attachment."""
    from connectors.cyops_utilities.builtins import download_file_from_cyops
    from django.conf import settings
    import os
    got = download_file_from_cyops(iri) or {}
    path = got.get('cyops_file_path')
    if not path:
        raise ConnectorError('FortiSOAR has no file at %s.' % iri)
    with open(os.path.join(settings.TMP_FILE_ROOT, path), 'rb') as handle:
        return got.get('filename') or os.path.basename(path), handle.read()
