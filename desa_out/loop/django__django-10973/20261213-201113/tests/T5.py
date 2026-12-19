from desa_obs import case, observe
import os
from unittest import mock

import django
from django.conf import settings

settings.configure(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.db.backends.postgresql.client import DatabaseClient


def launch_without_password():
    process = mock.MagicMock()
    process.__enter__.return_value = process
    process.communicate.return_value = (None, None)
    process.wait.return_value = process.poll.return_value = process.returncode = 0

    def popen(*args, **kwargs):
        observe('argv', list(args[0] if args else kwargs['args']))
        env = kwargs.get('env')
        child = dict(os.environ if env is None else env)
        path = child.get('PGPASSFILE', child.get(b'PGPASSFILE'))
        password = child.get('PGPASSWORD', child.get(b'PGPASSWORD'))
        observe('child_passfile', None if path is None else os.fsdecode(path))
        observe('child_password', None if password is None else os.fsdecode(password))
        return process

    with mock.patch.dict(os.environ, {'PGPASSFILE': '/home/user/.pgpass'}, clear=True), mock.patch('subprocess.Popen', side_effect=popen):
        DatabaseClient.runshell_db({'database': 'dbname'})


case('launch_without_password', lambda: launch_without_password())
