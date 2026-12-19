from desa_obs import case, observe
import signal
from unittest import mock

import django
from django.conf import settings

settings.configure(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.db.backends.postgresql.client import DatabaseClient


def launch_with_sigint_handler():
    def original(signum, frame):
        pass

    process = mock.MagicMock()
    process.__enter__.return_value = process
    process.communicate.return_value = (None, None)
    process.wait.return_value = process.poll.return_value = process.returncode = 0

    def popen(*args, **kwargs):
        observe('sigint_ignored_at_launch', signal.getsignal(signal.SIGINT) == signal.SIG_IGN)
        return process

    previous = signal.signal(signal.SIGINT, original)
    try:
        with mock.patch('subprocess.Popen', side_effect=popen):
            DatabaseClient.runshell_db({'database': 'dbname'})
        observe('sigint_restored', signal.getsignal(signal.SIGINT) == original)
    finally:
        signal.signal(signal.SIGINT, previous)


case('launch_with_sigint_handler', lambda: launch_with_sigint_handler())
