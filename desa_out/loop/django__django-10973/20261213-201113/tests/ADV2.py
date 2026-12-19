from desa_obs import case, observe
import os
from unittest import mock

import django
from django.conf import settings

settings.configure(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()


def run_dbshell(prefix, sd):
    from django.core.management.commands import dbshell
    from django.db.backends.postgresql.base import DatabaseWrapper
    wrapper = DatabaseWrapper(sd, 'default')
    process = mock.MagicMock()
    process.__enter__.return_value = process
    process.communicate.return_value = (None, None)
    process.wait.return_value = process.poll.return_value = process.returncode = 0

    def popen(*args, **kwargs):
        argv = args[0] if args else kwargs['args']
        observe(prefix + '_argv', [str(a) for a in argv])
        env = kwargs.get('env')
        child = dict(os.environ if env is None else env)
        pw = child.get('PGPASSWORD', child.get(b'PGPASSWORD'))
        observe(prefix + '_password', None if pw is None else os.fsdecode(pw))
        observe(prefix + '_has_passfile', 'PGPASSFILE' in child or b'PGPASSFILE' in child)
        return process

    with mock.patch.dict(os.environ, {}, clear=True), \
            mock.patch.object(dbshell, 'connections', {'default': wrapper}), \
            mock.patch('subprocess.Popen', side_effect=popen):
        dbshell.Command().handle(database='default')


full = {'NAME': 'mydb', 'USER': 'u', 'PASSWORD': 'p:w\\x', 'HOST': 'h', 'PORT': '5433', 'OPTIONS': {}}
bare = {'NAME': None, 'USER': '', 'PASSWORD': '', 'HOST': '', 'PORT': '', 'OPTIONS': {}}

case('full', lambda: run_dbshell('full', full))
case('bare', lambda: run_dbshell('bare', bare))
