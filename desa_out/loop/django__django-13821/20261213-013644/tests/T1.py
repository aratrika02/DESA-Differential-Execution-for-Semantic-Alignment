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

def check(version):
    from django.db.backends.sqlite3.base import check_sqlite_version
    info = tuple(map(int, version.split('.')))
    with mock.patch.object(dbapi2, 'sqlite_version_info', info), mock.patch.object(dbapi2, 'sqlite_version', version):
        check_sqlite_version()
    return 'no exception'

case('check_3_8_3', lambda: check('3.8.3'))
case('check_3_8_11', lambda: check('3.8.11'))
