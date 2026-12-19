from desa_obs import case, observe
import os
from unittest import mock

import django
from django.conf import settings

settings.configure(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.db.backends.postgresql.client import DatabaseClient


def launch_with_punctuation():
    process = mock.MagicMock()
    process.__enter__.return_value = process
    process.communicate.return_value = (None, None)
    process.wait.return_value = process.poll.return_value = process.returncode = 0

    def popen(*args, **kwargs):
        env = kwargs.get('env')
        child = dict(os.environ if env is None else env)
        password = child.get('PGPASSWORD', child.get(b'PGPASSWORD'))
        observe('child_password', None if password is None else os.fsdecode(password))
        return process

    with mock.patch.dict(os.environ, {}, clear=True), mock.patch('subprocess.Popen', side_effect=popen):
        DatabaseClient.runshell_db({'database': 'dbname', 'password': r'some:pass\word'})


case('launch_with_punctuation', lambda: launch_with_punctuation())
