"""Reproduce: postgres dbshell client should use subprocess.run + PGPASSWORD.

The issue asks that django.db.backends.postgresql.client pass the password to
psql through the PGPASSWORD environment variable of a subprocess.run() call
instead of writing a temporary .pgpass file and mutating os.environ.
"""
import os
from unittest import mock

import django
from django.conf import settings

settings.configure(
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': 'dbname',
        },
    },
    INSTALLED_APPS=[],
)
django.setup()

from django.db.backends.postgresql.client import DatabaseClient  # noqa: E402

run_calls = []
check_call_calls = []
pgpassfile_seen = []


def fake_run(*args, **kwargs):
    run_calls.append((args, kwargs))
    pgpassfile_seen.append('PGPASSFILE' in os.environ)
    return mock.Mock(returncode=0)


def fake_check_call(*args, **kwargs):
    check_call_calls.append((args, kwargs))
    pgpassfile_seen.append('PGPASSFILE' in os.environ)
    return 0


dbinfo = {
    'database': 'dbname',
    'user': 'someuser',
    'password': 'somepassword',
    'host': 'somehost',
    'port': '444',
}

with mock.patch('subprocess.run', new=fake_run), \
        mock.patch('subprocess.check_call', new=fake_check_call):
    DatabaseClient.runshell_db(dbinfo)

print('subprocess.run calls: %r' % (run_calls,))
print('subprocess.check_call calls: %r' % (check_call_calls,))
print('PGPASSFILE set in os.environ during the subprocess call: %r'
      % (pgpassfile_seen,))

problem = None
if not run_calls:
    problem = (
        'subprocess.run() was never used by DatabaseClient.runshell_db(); '
        'it called subprocess.check_call() instead, so no custom environment '
        'with PGPASSWORD could be passed to psql.'
    )
else:
    env = run_calls[0][1].get('env')
    print('env passed to subprocess.run: %r' % (env,))
    if not env or env.get('PGPASSWORD') != 'somepassword':
        problem = (
            'subprocess.run() was called without PGPASSWORD in its env: %r'
            % (env,)
        )

if problem:
    print(problem)
    print('BUG_REPRODUCED')
else:
    print('subprocess.run() received PGPASSWORD in its environment.')
    print('BUG_NOT_REPRODUCED')
