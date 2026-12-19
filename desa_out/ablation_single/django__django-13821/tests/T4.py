from desa_obs import case, observe
from importlib import import_module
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


def load_backend():
    with mock.patch.object(dbapi2, 'sqlite_version_info', (3, 9, 0)), \
            mock.patch.object(dbapi2, 'sqlite_version', '3.9.0'):
        import_module('django.db.backends.sqlite3.base')


case('import_3_9_0', lambda: load_backend())
