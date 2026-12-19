from desa_obs import case, observe
import os
from unittest import mock

import django
from django.conf import settings

settings.configure(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.db.backends.postgresql.client import DatabaseClient


def launch_with_user_passfile():
    original = '/home/user/.pgpass'
    process = mock.MagicMock()
    process.__enter__.return_value = process
    process.communicate.return_value = (None, None)
    process.wait.return_value = process.poll.return_value = process.returncode = 0

    def popen(*args, **kwargs):
        observe('parent_passfile_unchanged_at_launch', os.environ.get('PGPASSFILE') == original)
        observe('parent_password_at_launch', os.environ.get('PGPASSWORD'))
        env = kwargs.get('env')
        child = dict(os.environ if env is None else env)
        path = child.get('PATH', child.get(b'PATH'))
        observe('child_path', None if path is None else os.fsdecode(path))
        return process

    with mock.patch.dict(os.environ, {'PGPASSFILE': original, 'PATH': '/custom/bin'}, clear=True), mock.patch('subprocess.Popen', side_effect=popen):
        DatabaseClient.runshell_db({'database': 'dbname', 'password': 'somepassword'})
        observe('parent_passfile_after', os.environ.get('PGPASSFILE'))


case('launch_with_user_passfile', lambda: launch_with_user_passfile())
