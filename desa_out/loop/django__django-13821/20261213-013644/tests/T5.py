from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
from sqlite3 import dbapi2
from unittest import mock
import django
from django.conf import settings

def query():
    settings.configure(
        DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
        INSTALLED_APPS=[], USE_TZ=True,
    )
    with mock.patch.object(dbapi2, 'sqlite_version_info', (3, 11, 0)), mock.patch.object(dbapi2, 'sqlite_version', '3.11.0'):
        django.setup()
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            return cursor.fetchone()[0]

case('query_with_3_11_0', lambda: query())
