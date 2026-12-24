from connectors.core.connector import Connector, ConnectorError, get_logger

from . import bot
from .operations import OPERATIONS, check_health

logger = get_logger('slack-v2')


class SlackV2(Connector):
    def execute(self, config, operation, params, **kwargs):
        action = OPERATIONS.get(operation)
        if action is None:
            raise ConnectorError('Unknown operation: %s' % operation)
        try:
            return action(config, params or {})
        except ConnectorError:
            raise
        except Exception as err:
            logger.exception('%s failed', operation)
            raise ConnectorError('%s failed: %s' % (operation, err))

    def check_health(self, config):
        return check_health(config)

    # The bot runs as one separate process per configuration that has it switched on.

    def on_add_config(self, config, active):
        if active:
            self._apply(config)

    def on_update_config(self, old_config, new_config, active):
        if active:
            self._apply(new_config)

    def on_delete_config(self, config):
        bot.stop(config.get('config_id'))

    def on_activate(self, config):
        for one in self._all(config):
            self._apply(one)

    def on_app_start(self, config, active):
        if active:
            self.on_activate(config)

    def on_deactivate(self, config):
        bot.stop_all()

    def teardown(self, config):
        bot.stop_all()

    @staticmethod
    def _all(config):
        return [one for one in (config or {}).values() if isinstance(one, dict)]

    @staticmethod
    def _apply(config):
        try:
            if config.get('enable_slack_bot'):
                bot.start(config)
            else:
                bot.stop(config.get('config_id'))
        except Exception:
            logger.exception('The Slack bot could not be started or stopped')
