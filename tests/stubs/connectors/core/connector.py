import logging


class ConnectorError(Exception):
    pass


class Connector(object):
    pass


def get_logger(name):
    return logging.getLogger(name)
