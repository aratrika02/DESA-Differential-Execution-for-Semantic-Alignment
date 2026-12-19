from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
import re
from sqlite3 import dbapi2
from unittest import mock
import django
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

def check():
    settings.configure(
        DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
        INSTALLED_APPS=[], USE_TZ=True,
    )
    django.setup()
    from django.db.backends.sqlite3.base import check_sqlite_version
    with mock.patch.object(dbapi2, 'sqlite_version_info', (3, 8, 2)), mock.patch.object(dbapi2, 'sqlite_version', '3.8.2'):
        try:
            check_sqlite_version()
        except ImproperlyConfigured as exc:
            observe('version_error', re.sub(r'(?<![\d.])3\.9(?!\d|\.\d)', '3.9.0', str(exc)))
            raise

case('check_3_8_2', lambda: check())
