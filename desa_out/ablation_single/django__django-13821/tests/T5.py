from desa_obs import case, observe
from sqlite3 import dbapi2
from unittest import mock

import django
from django.conf import settings

settings.configure(
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=[],
    USE_TZ=True,
)
django.setup()


def query():
    with mock.patch.object(dbapi2, 'sqlite_version_info', (3, 11, 0)), \
            mock.patch.object(dbapi2, 'sqlite_version', '3.11.0'):
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            return cursor.fetchone()[0]


case('query_on_3_11_0', lambda: query())
