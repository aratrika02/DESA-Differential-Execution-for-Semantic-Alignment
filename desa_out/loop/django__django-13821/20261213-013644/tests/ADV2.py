from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
import tempfile
import os
import shutil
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
TMP = tempfile.mkdtemp()


def patched(version):
    info = tuple(map(int, version.split('.')))
    return mock.patch.object(dbapi2, 'sqlite_version_info', info), \
        mock.patch.object(dbapi2, 'sqlite_version', version)


def check(version):
    from django.db.backends.sqlite3.base import check_sqlite_version
    p1, p2 = patched(version)
    with p1, p2:
        check_sqlite_version()
    return 'no exception'


def file_wrapper():
    from django.db import connection
    from django.db.backends.sqlite3.base import DatabaseWrapper
    sd = dict(connection.settings_dict)
    sd['NAME'] = os.path.join(TMP, 'file.sqlite3')
    return DatabaseWrapper(sd, 'file_alias')


def file_skips(version):
    w = file_wrapper()
    p1, p2 = patched(version)
    with p1, p2:
        skips = w.features.django_test_skips
    observe('file_db_skip_count_' + version.replace('.', '_'), len(skips))
    return MSG in skips


def file_json():
    w = file_wrapper()
    try:
        return w.features.supports_json_field
    finally:
        w.close()


case('check_3_8_11', lambda: check('3.8.11'))
case('check_3_8_4', lambda: check('3.8.4'))
case('check_3_11_0', lambda: check('3.11.0'))
case('file_db_skip_flag_3_9_0', lambda: file_skips('3.9.0'))
case('file_db_json_supported', file_json)
shutil.rmtree(TMP, ignore_errors=True)
