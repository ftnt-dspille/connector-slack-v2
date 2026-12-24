"""The connector runs against mockpack's Slack pack, a stateful Slack over real HTTP and WebSockets.

Set MOCKPACK_SLACK_PACK to the folder of that pack (packs/slack in the mockpack repository) with mockpack installed.
Without it only the tests that need no server run. No FortiSOAR is needed: tests/stubs stands in for its SDK."""
import importlib
import os
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / 'tests/stubs')]


def part(name):
    return importlib.import_module('slack-v2.' + name)


@pytest.fixture(scope='session')
def pack():
    path = os.environ.get('MOCKPACK_SLACK_PACK')
    if not path:
        pytest.skip('MOCKPACK_SLACK_PACK is not set')
    return path


@pytest.fixture
def server(pack):
    from mockpack.server.testing import serve_in_thread
    with serve_in_thread([pack]) as base:
        yield base


@pytest.fixture
def config(server):
    return {'config_id': str(uuid.uuid4()), 'server_url': server + '/slack', 'slack_token': 'xoxb-mock', 'verify_ssl': True}


@pytest.fixture
def run(config):
    connector = part('connector').SlackV2()
    return lambda operation, **params: connector.execute(config, operation, params)
