"""A FortiSOAR manual input as a Slack form, and the answer back into the values the playbook waits for."""
import html
import json
import re
from datetime import datetime, timezone

SUBMIT = 'fsr_submit'
FIELD = 'fsr_field'
MOST_BLOCKS = 50
MOST_CHOICES = 100
LONGEST_VALUE = 150
MANY = {'multiselect', 'multiselectpicklist'}


def cut(text, size):
    text = str(text or '')
    return text if len(text) <= size else text[:size - 3] + '...'


def mrkdwn(text):
    """The HTML of a playbook step's description as Slack's own markup."""
    text = str(text or '')
    if not re.search(r'<[a-zA-Z/][^>]*>', text):
        return text.strip()
    text = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', '', text)
    text = re.sub(r'(?is)<a\s[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
                  lambda m: '<%s|%s>' % (m.group(1), re.sub(r'<[^>]+>', '', m.group(2)) or m.group(1)), text)
    links = []

    def keep(match):
        links.append(match.group(0))
        return '\x00%d\x00' % (len(links) - 1)
    text = re.sub(r'<(?:https?|mailto):[^>]*>', keep, text)
    text = re.sub(r'(?i)<li[^>]*>', '\n- ', text)
    text = re.sub(r'(?i)<br\s*/?>|</(p|div|h[1-6]|tr|ul|ol)>', '\n', text)
    for tags, mark in (('b|strong|h[1-6]', '*'), ('i|em', '_'), ('s|del|strike', '~'), ('code', '`')):
        text = re.sub(r'(?is)<(%s)(?:\s[^>]*)?>\s*(.+?)\s*</\1>' % tags, r'%s\2%s' % (mark, mark), text)
    text = html.unescape(re.sub(r'<[^>]+>', '', text)).replace('\xa0', ' ')
    text = re.sub(r'\x00(\d+)\x00', lambda m: links[int(m.group(1))], text)
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def kind_of(field):
    return str(field.get('formType') or field.get('dataType') or field.get('type') or 'text')


def choices_of(field, look_up=None):
    """[(shown, value)] for a field with a fixed list; None when the field is free text."""
    kind = kind_of(field)
    options = field.get('options')
    if kind in ('dynamicList', 'select', 'multiselect') and options:
        if isinstance(options, str):
            options = [part.strip() for part in options.split(',') if part.strip()]
        out = []
        for option in options:
            if isinstance(option, dict):
                value = option.get('value', option.get('itemValue', option.get('name')))
                out.append((option.get('label') or option.get('title') or option.get('name') or value, value))
            else:
                out.append((option, option))
        return out
    if kind in ('picklist', 'multiselectpicklist', 'lookup') and look_up:
        return look_up(field) or None
    return None


def _plain(text, size=75):
    return {'type': 'plain_text', 'text': cut(text, size) or ' '}


def _option(shown, value):
    return {'text': _plain(shown), 'value': str(value)}


def _moment(value):
    if isinstance(value, bool) or value in (None, ''):
        return None
    try:
        return datetime.fromtimestamp(float(value), timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    try:
        found = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)


def _element(field, choices):
    kind, default = kind_of(field), field.get('defaultValue')
    hint = field.get('placeholder')
    if choices is not None:
        options = [_option(shown, value) for shown, value in choices[:MOST_CHOICES]]
        many = kind in MANY or field.get('collection') is True
        element = {'type': 'multi_static_select' if many else 'static_select', 'options': options}
        wanted = default if isinstance(default, list) else [default]
        wanted = [w.get('itemValue') or w.get('@id') if isinstance(w, dict) else w for w in wanted]
        chosen = [o for o, (_, value) in zip(options, choices) if value in wanted]
        if chosen:
            element.update({'initial_options': chosen} if many else {'initial_option': chosen[0]})
    elif kind == 'checkbox':
        option = _option(field.get('label') or field.get('name'), 'true')
        element = {'type': 'checkboxes', 'options': [option]}
        if default is True or str(default).lower() == 'true':
            element['initial_options'] = [option]
    elif kind == 'date':
        element, day = {'type': 'datepicker'}, _moment(default)
        if day:
            element['initial_date'] = day.strftime('%Y-%m-%d')
    elif kind == 'datetime':
        element, day = {'type': 'datetimepicker'}, _moment(default)
        if day:
            element['initial_date_time'] = int(day.timestamp())
    elif kind in ('integer', 'decimal', 'number'):
        element = {'type': 'number_input', 'is_decimal_allowed': kind != 'integer'}
    elif kind == 'email':
        element = {'type': 'email_text_input'}
    elif kind == 'url':
        element = {'type': 'url_text_input'}
    else:
        element = {'type': 'plain_text_input',
                   'multiline': kind in ('textarea', 'richtext', 'html', 'json', 'object', 'array')}
    if element['type'].endswith('_input') and default not in (None, '') and not isinstance(default, bool):
        element['initial_value'] = json.dumps(default) if isinstance(default, (dict, list)) else str(default)
    if hint and element['type'] not in ('checkboxes', 'datetimepicker'):
        element['placeholder'] = _plain(hint, 150)
    return element


def to_blocks(form, look_up=None):
    """(blocks, fallback text) for the payload FortiSOAR hands to a chat channel.

    Every button carries the ids needed to resume, and each field's name and kind travel in its block id, so the
    bot keeps no memory of open forms and a restart loses nothing.
    """
    schema = (form.get('input') or {}).get('schema') or {}
    title = mrkdwn(schema.get('title')) or 'FortiSOAR needs your input'
    blocks = [{'type': 'header', 'text': _plain(re.sub(r'[*_~`]', '', title), 150)}]
    text = mrkdwn(schema.get('description'))
    blocks += [{'type': 'section', 'text': {'type': 'mrkdwn', 'text': text[i:i + 2900]}}
               for i in range(0, min(len(text), 11600), 2900)]
    fields = [f for f in schema.get('inputVariables') or [] if isinstance(f, dict) and f.get('name')]
    if len(blocks) + len(fields) + 1 > MOST_BLOCKS:
        raise ValueError('The form has %d fields. Slack shows %d at most.' % (len(fields), MOST_BLOCKS - 1 - len(blocks)))
    for number, field in enumerate(fields):
        choices = choices_of(field, look_up)
        if choices is not None and (not choices or any(len(str(value)) > LONGEST_VALUE for _, value in choices)):
            choices = None  # nothing to pick from, or values Slack would refuse: the person types the answer
        label = field.get('label') or field.get('title') or field['name']
        note = mrkdwn(field.get('tooltip') or field.get('description'))
        if choices is not None and len(choices) > MOST_CHOICES:
            note = ('Only the first %d of %d choices are shown. ' % (MOST_CHOICES, len(choices)) + note).strip()
        block = {'type': 'input', 'block_id': '%s:%d' % (FIELD, number), 'label': _plain(label, 2000),
                 'element': dict(_element(field, choices), action_id=cut(field['name'], 255)),
                 'optional': not field.get('required') or kind_of(field) == 'checkbox'}
        if note:
            block['hint'] = _plain(note, 2000)
        blocks.append(block)
    buttons = []
    for number, option in enumerate((form.get('response_mapping') or {}).get('options') or []):
        value = json.dumps([form.get('workflow'), form.get('id'), form.get('step_id'), option.get('step_iri')])
        button = {'type': 'button', 'action_id': '%s:%d' % (SUBMIT, number), 'value': value,
                  'text': _plain(option.get('option') or 'Submit')}
        if option.get('primary'):
            button['style'] = 'primary'
        buttons.append(button)
    if not buttons:
        raise ValueError('The input has no answer button (response_mapping.options is empty).')
    blocks.append({'type': 'actions', 'block_id': SUBMIT, 'elements': buttons[:25]})
    return blocks, cut(title, 300)


def is_answer(payload):
    actions = payload.get('actions') or [{}]
    return str(actions[0].get('action_id', '')).startswith(SUBMIT + ':')


def _value(state):
    kind = state.get('type')
    if kind == 'multi_static_select':
        return [option['value'] for option in state.get('selected_options') or []]
    if kind == 'static_select':
        return (state.get('selected_option') or {}).get('value')
    if kind == 'checkboxes':
        return bool(state.get('selected_options'))
    if kind == 'datepicker':
        day = _moment(state.get('selected_date'))
        return int(day.timestamp()) if day else None
    if kind == 'datetimepicker':
        return state.get('selected_date_time')
    value = state.get('value')
    if kind == 'number_input' and value not in (None, ''):
        number = float(value)
        return int(number) if number.is_integer() and '.' not in str(value) else number
    return value


def read_answer(payload):
    """What a click on one of our buttons says: the ids to resume with, the button, and the raw field values."""
    action = payload['actions'][0]
    workflow, manual_input, step, step_iri = json.loads(action['value'])
    blocks = {b.get('block_id'): b for b in (payload.get('message') or {}).get('blocks') or []}
    values, missing = {}, []
    for block_id, entries in ((payload.get('state') or {}).get('values') or {}).items():
        if not block_id.startswith(FIELD + ':'):
            continue
        block = blocks.get(block_id) or {}
        for name, state in entries.items():
            value = _value(state)
            if block.get('optional') is False and value in (None, '', []):
                missing.append(((block.get('label') or {}).get('text')) or name)
            values[name] = value
    return {'workflow': workflow, 'manual_input': manual_input, 'step': step, 'step_iri': step_iri,
            'button': action.get('text', {}).get('text', ''), 'values': values, 'missing': missing}
