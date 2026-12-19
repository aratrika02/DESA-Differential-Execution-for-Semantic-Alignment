from desa_obs import case, observe
import subprocess
from unittest import mock

import django
from django.conf import settings

settings.configure(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.db.backends.postgresql.client import DatabaseClient


def nonzero_exit():
    process = mock.MagicMock()
    process.__enter__.return_value = process
    process.args = ['psql', 'dbname']
    process.communicate.return_value = (None, None)
    process.wait.return_value = process.poll.return_value = process.returncode = 1
    with mock.patch('subprocess.Popen', return_value=process):
        try:
            DatabaseClient.runshell_db({'database': 'dbname'})
        except subprocess.CalledProcessError as exc:
            observe('exit_status', exc.returncode)
            raise


case('nonzero_exit', lambda: nonzero_exit())
