from desa_obs import case, observe
from importlib import import_module
from sqlite3 import dbapi2
from unittest import mock

import django
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

settings.configure(
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=[],
    USE_TZ=True,
)
django.setup()


def load_backend():
    with mock.patch.object(dbapi2, 'sqlite_version_info', (3, 8, 2)), \
            mock.patch.object(dbapi2, 'sqlite_version', '3.8.2'):
        try:
            import_module('django.db.backends.sqlite3.base')
        except ImproperlyConfigured as exc:
            observe('version_error', str(exc))
            raise


case('import_3_8_2', lambda: load_backend())
