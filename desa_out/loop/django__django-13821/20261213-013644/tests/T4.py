from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
from sqlite3 import dbapi2
from unittest import mock
import django
from django.conf import settings

def load_backend():
    settings.configure(
        DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
        INSTALLED_APPS=[], USE_TZ=True,
    )
    with mock.patch.object(dbapi2, 'sqlite_version_info', (3, 9, 0)), mock.patch.object(dbapi2, 'sqlite_version', '3.9.0'):
        django.setup()
        from django.db.backends.sqlite3 import base

case('import_with_3_9_0', lambda: load_backend())
