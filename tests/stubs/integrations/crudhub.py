"""Stands in for FortiSOAR: answers what the bot asks and writes every call to the file named in SOAR_CALLS."""
import json
import os

PLAYBOOKS = [{'uuid': 'p-1', 'name': 'Enrich IP', 'parameters': ['indicatorVal'], 'recordTags': ['bot_enabled', 'enrichIP']},
             {'uuid': 'p-2', 'name': 'Create Alert', 'parameters': [], 'recordTags': ['/api/3/tags/bot_enabled', '/api/3/tags/createAlert']}]
LISTS = {'/api/3/picklist_names': [{'@id': '/api/3/picklist_names/1', 'name': 'Severity'}],
         '/api/3/picklists': [{'listName': '/api/3/picklist_names/1', 'itemValue': 'High', 'orderIndex': 1},
                              {'listName': '/api/3/picklist_names/1', 'itemValue': 'Low', 'orderIndex': 0},
                              {'listName': '/api/3/picklist_names/2', 'itemValue': 'Other', 'orderIndex': 0}],
         '/api/rule/api/channel/': [{'uuid': 'c-1', 'name': 'Slack', 'config': {'connector': 'slack', 'version': '3.0.0', 'config': ''}},
                                    {'uuid': 'c-2', 'name': 'Email Notification', 'config': {'connector': 'smtp'}}],
         '/api/3/people': [{'@id': '/api/3/people/3f2b8c1e-0000-4000-8000-000000000001', 'name': 'Carol Chen'}]}


def make_request(url, method, body=None, *args, **kwargs):
    path = os.environ.get('SOAR_CALLS')
    if path:
        with open(path, 'a') as handle:
            handle.write(json.dumps({'url': url, 'method': method, 'body': body}) + '\n')
    if '/wfinput_resume/' in url and '/workflows/999/' in url:
        raise Exception('The linked playbook is either no longer active or has already been resumed.')
    if url.startswith('/api/query/workflows'):
        return {'hydra:member': PLAYBOOKS}
    rows = LISTS.get(url.split('?')[0])
    return {'hydra:member': rows, 'hydra:totalItems': len(rows)} if rows is not None else {'task_id': 't-1'}
