"""Starts, stops and watches the bot: one process per configuration.

A bot holds a lock on its own file for as long as it lives, so "is it running" never depends on a stale pid.
Tokens reach the process over its standard input: never on the command line, never on disk.
"""
import fcntl
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time

from connectors.core.connector import ConnectorError, get_logger

logger = get_logger('slack-v2')

LOG_FOLDER = '/var/log/cyops/cyops-integrations'
HERE = os.path.dirname(os.path.abspath(__file__))


def folder():
    """A folder only this user can read, for locks and states.

    Not a temporary one where FortiSOAR runs: those differ between its processes and are cleaned while a bot lives,
    and either would let a second bot start.
    """
    if os.access(LOG_FOLDER, os.W_OK):
        path = os.path.join(LOG_FOLDER, '.slack-v2-bot')
    else:
        path = os.path.join(tempfile.gettempdir(), 'slack-v2-bot-%d' % os.getuid())
    os.makedirs(path, mode=0o700, exist_ok=True)
    state = os.lstat(path)
    if os.path.islink(path) or state.st_uid != os.getuid() or state.st_mode & 0o077:
        raise ConnectorError('%s belongs to someone else. Remove it.' % path)
    return path


def _file(config_id, ending):
    name = re.sub(r'[^A-Za-z0-9-]', '', str(config_id or ''))
    if not name:
        raise ConnectorError('Save the configuration first.')
    return os.path.join(folder(), name + ending)


def mark(config):
    """Changes whenever the settings or this connector's files change."""
    wanted = {k: config.get(k) for k in ('server_url', 'slack_token', 'app_token', 'verify_ssl', 'allowed_users')}
    files = [(n, int(os.stat(os.path.join(HERE, n)).st_mtime)) for n in sorted(os.listdir(HERE)) if n.endswith('.py')]
    return hashlib.sha256((HERE + str(files) + json.dumps(wanted, sort_keys=True, default=str)).encode()).hexdigest()


def write_state(config_id, **state):
    path = _file(config_id, '.json')
    with open(path + '.new', 'w') as handle:
        json.dump(dict({'pid': os.getpid(), 'at': int(time.time())}, **state), handle)
    os.replace(path + '.new', path)


def read_state(config_id):
    try:
        with open(_file(config_id, '.json')) as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def take_lock(config_id):
    """The open lock file, or None when another process has it."""
    handle = open(_file(config_id, '.lock'), 'a')
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return handle
    except OSError:
        handle.close()
        return None


def running(config_id):
    lock = take_lock(config_id)
    if lock is None:
        return True
    lock.close()
    return False


def _python():
    # Under uwsgi sys.executable is uwsgi itself.
    path = os.path.join(sys.prefix, 'bin', 'python')
    return path if os.path.exists(path) else sys.executable


def start(config, wait=0):
    """Start the bot for this configuration, or leave it alone when it runs with the same settings already."""
    config_id = config.get('config_id')
    if running(config_id):
        if read_state(config_id).get('mark') == mark(config):
            return
        stop(config_id)
    write_state(config_id, state='starting', error='', mark=mark(config), pid=0)  # its own pid follows
    import connectors
    roots = list(connectors.__path__)
    env = dict(os.environ, PYTHONPATH=os.path.dirname(os.path.abspath(roots[0])))
    process = subprocess.Popen([_python(), os.path.join(HERE, 'run_bot.py')], stdin=subprocess.PIPE,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=folder(), env=env,
                               start_new_session=True)
    process.stdin.write(json.dumps(config, default=str).encode())
    process.stdin.close()
    logger.info('Slack bot started for configuration %s (process %s)', config_id, process.pid)
    until = time.time() + wait
    while time.time() < until and read_state(config_id).get('state') != 'connected':
        time.sleep(0.1)


def stop(config_id):
    if not config_id:
        return
    pid = read_state(config_id).get('pid')
    for sign in (signal.SIGTERM, signal.SIGKILL):
        if not pid or not running(config_id):
            break
        try:
            os.kill(int(pid), sign)
        except ProcessLookupError:
            break
        except PermissionError:
            # An upgrade may run as another user. The bot ends by itself once its folder is gone.
            logger.warning('Not allowed to stop the Slack bot %s', pid)
            break
        for _ in range(50):
            if not running(config_id):
                break
            time.sleep(0.1)
    if not running(config_id):
        for ending in ('.json', '.lock'):
            try:
                os.remove(_file(config_id, ending))
            except OSError:
                pass


def stop_all():
    try:
        names = [n[:-5] for n in os.listdir(folder()) if n.endswith('.json')]
    except (OSError, ConnectorError):
        return
    for name in names:
        stop(name)


def problem(config):
    """Why the bot of this configuration is not listening, or ''. Starts it again when it died."""
    config_id = config.get('config_id')
    if not config_id:
        return ''
    state = read_state(config_id)
    if not running(config_id):
        if state:
            start(config, wait=5)
            state = read_state(config_id)
        else:
            return 'The bot is not running. Save the configuration once more to start it.'
    return state.get('error') or ''
