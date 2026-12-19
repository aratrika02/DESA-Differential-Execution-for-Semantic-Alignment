from desa_obs import case, observe
import os
import subprocess
from unittest import mock

import django
from django.conf import settings

settings.configure(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()


def launch_with_password():
    process = mock.MagicMock()
    process.__enter__.return_value = process
    process.communicate.return_value = (None, None)
    process.wait.return_value = process.poll.return_value = process.returncode = 0

    def popen(*args, **kwargs):
        argv = args[0] if args else kwargs['args']
        process.args = argv
        observe('argv', list(argv))
        explicit = kwargs.get('env')
        supplied = {} if explicit is None else dict(explicit)
        password = supplied.get('PGPASSWORD', supplied.get(b'PGPASSWORD'))
        observe('explicit_password', None if password is None else os.fsdecode(password))
        effective = dict(os.environ) if explicit is None else supplied
        observe('child_has_pgpassfile', 'PGPASSFILE' in effective or b'PGPASSFILE' in effective)
        return process

    params = {'database': 'dbname', 'user': 'someuser', 'password': 'somepassword', 'host': 'somehost', 'port': '444'}
    with mock.patch.dict(os.environ, {}, clear=True), mock.patch('subprocess.Popen', side_effect=popen), mock.patch('subprocess.run', wraps=subprocess.run) as run:
        from django.db.backends.postgresql.client import DatabaseClient
        DatabaseClient.runshell_db(params)
        observe('used_run', run.called)


case('launch_with_password', lambda: launch_with_password())
