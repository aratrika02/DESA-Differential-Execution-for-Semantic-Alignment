from desa_obs import case, observe
import os
import sys
from unittest import mock

import django
from django.conf import settings

settings.configure(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()


def load_wrapper():
    try:
        from django.db.backends.postgresql.base import DatabaseWrapper
        return DatabaseWrapper
    except Exception:
        for k in [k for k in sys.modules if k.startswith('django.db.backends.postgresql')]:
            del sys.modules[k]
        for n in ('psycopg2', 'psycopg2.extensions', 'psycopg2.extras'):
            sys.modules[n] = mock.MagicMock()
        from django.db.backends.postgresql.base import DatabaseWrapper
        return DatabaseWrapper


def run_dbshell(prefix, extra):
    from django.core.management.commands import dbshell
    sd = {'ENGINE': 'django.db.backends.postgresql', 'ATOMIC_REQUESTS': False, 'AUTOCOMMIT': True,
          'CONN_MAX_AGE': 0, 'TIME_ZONE': None, 'TEST': {}, 'OPTIONS': {}}
    sd.update(extra)
    wrapper = load_wrapper()(sd, 'default')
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


full = {'NAME': 'mydb', 'USER': 'u', 'PASSWORD': 'p:w\\x', 'HOST': 'h', 'PORT': '5433'}
bare = {'NAME': None, 'USER': '', 'PASSWORD': '', 'HOST': '', 'PORT': ''}

case('full', lambda: run_dbshell('full', full))
case('bare', lambda: run_dbshell('bare', bare))
