"""The bot's process: loads this folder as a package, whatever its name, and listens."""
import importlib
import json
import os
import sys

if __name__ == '__main__':
    here = os.path.dirname(os.path.abspath(__file__))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'integrations.settings')
    sys.path[0] = os.path.dirname(here)
    settings = json.loads(sys.stdin.buffer.read())
    importlib.import_module(os.path.basename(here) + '.listener').main(settings)
