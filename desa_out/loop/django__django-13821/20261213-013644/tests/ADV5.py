from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
import functools
from sqlite3 import dbapi2
from unittest import mock
import django
from django.conf import settings

settings.configure(
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=[], USE_TZ=True,
)
django.setup()

from django.utils.functional import SimpleLazyObject

MSG = 'Nondeterministic failure on SQLite < 3.27.'


def patched(version):
    info = tuple(map(int, version.split('.')))
    return mock.patch.object(dbapi2, 'sqlite_version_info', info), \
        mock.patch.object(dbapi2, 'sqlite_version', version)


def lazy_check(version):
    from django.db.backends.sqlite3.base import check_sqlite_version
    lazy = SimpleLazyObject(check_sqlite_version)
    p1, p2 = patched(version)
    with p1, p2:
        lazy._setup()
    return 'no exception'


def lazy_skips(version):
    from django.db import connection
    from django.db.backends.sqlite3.features import DatabaseFeatures
    features = DatabaseFeatures(connection)
    lazy = SimpleLazyObject(functools.partial(DatabaseFeatures.django_test_skips.func, features))
    p1, p2 = patched(version)
    with p1, p2:
        lazy._setup()
    return MSG in lazy._wrapped


def lazy_json():
    from django.db import connection
    from django.db.backends.sqlite3.features import DatabaseFeatures
    features = DatabaseFeatures(connection)
    lazy = SimpleLazyObject(functools.partial(DatabaseFeatures.supports_json_field.func, features))
    lazy._setup()
    return lazy._wrapped


for v in ['3.8.7', '3.8.11', '3.9.0', '3.11.0']:
    case('lazy_check_' + v.replace('.', '_'), (lambda v=v: lazy_check(v)))
case('lazy_skips_flag_3_9_0', lambda: lazy_skips('3.9.0'))
case('lazy_json_supported', lazy_json)
