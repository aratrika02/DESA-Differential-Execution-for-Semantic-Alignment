from desa_obs import case, observe
from unittest import mock

import django
from django.conf import settings

settings.configure(DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.management.base import CommandError
from django.core.management.commands import dbshell
from django.db.backends.postgresql.client import DatabaseClient


def missing_psql():
    connection = mock.Mock()
    connection.get_connection_params.return_value = {'database': 'dbname'}
    connection.client = DatabaseClient(connection)
    with mock.patch.object(dbshell, 'connections', {'default': connection}), mock.patch('subprocess.Popen', side_effect=FileNotFoundError('psql')):
        try:
            dbshell.Command().handle(database='default')
        except CommandError as exc:
            observe('diagnostic', str(exc))
            raise


case('missing_psql', lambda: missing_psql())
