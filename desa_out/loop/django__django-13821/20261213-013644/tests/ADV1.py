from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
from sqlite3 import dbapi2
from unittest import mock
import django
from django.conf import settings

settings.configure(
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=[], USE_TZ=True,
)
django.setup()

MSG = 'Nondeterministic failure on SQLite < 3.27.'


def check(version):
    from django.db.backends.sqlite3.base import check_sqlite_version
    info = tuple(map(int, version.split('.')))
    with mock.patch.object(dbapi2, 'sqlite_version_info', info), \
            mock.patch.object(dbapi2, 'sqlite_version', version):
        check_sqlite_version()
    return 'no exception'


def skips_flag(version):
    from django.db import connection
    from django.db.backends.sqlite3.features import DatabaseFeatures
    info = tuple(map(int, version.split('.')))
    with mock.patch.object(dbapi2, 'sqlite_version_info', info), \
            mock.patch.object(dbapi2, 'sqlite_version', version):
        skips = DatabaseFeatures(connection).django_test_skips
    return MSG in skips


def json_supported():
    from django.db import connection
    from django.db.backends.sqlite3.features import DatabaseFeatures
    return DatabaseFeatures(connection).supports_json_field


case('check_3_8_7', lambda: check('3.8.7'))
case('check_3_9_0', lambda: check('3.9.0'))
case('skips_flag_3_11', lambda: skips_flag('3.11.0'))
case('skips_flag_3_30', lambda: skips_flag('3.30.0'))
case('json_supported', json_supported)
