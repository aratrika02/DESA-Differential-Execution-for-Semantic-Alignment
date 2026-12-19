from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
import importlib
from sqlite3 import dbapi2
from unittest import mock
import django
from django.conf import settings

settings.configure(
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=[], USE_TZ=True,
)
django.setup()

from django.db.backends.sqlite3 import base


def reload_with(version):
    info = tuple(map(int, version.split('.')))
    with mock.patch.object(dbapi2, 'sqlite_version_info', info), \
            mock.patch.object(dbapi2, 'sqlite_version', version):
        importlib.reload(base)
    return 'loaded'


for v in ['3.8.7', '3.8.10', '3.8.2', '3.9.0', '3.11.0']:
    case('reload_' + v.replace('.', '_'), (lambda v=v: reload_with(v)))
