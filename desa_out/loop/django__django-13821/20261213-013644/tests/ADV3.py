from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
import os
import importlib.util
from sqlite3 import dbapi2
from unittest import mock
import django
from django.conf import settings

settings.configure(
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=[], USE_TZ=True,
)
django.setup()

BASE_PATH = os.path.join(os.path.dirname(django.__file__), 'db', 'backends', 'sqlite3', 'base.py')
COUNTER = [0]


def fresh_import(version):
    info = tuple(map(int, version.split('.')))
    COUNTER[0] += 1
    name = 'django.db.backends.sqlite3._fresh_base_%d' % COUNTER[0]
    spec = importlib.util.spec_from_file_location(name, BASE_PATH)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.object(dbapi2, 'sqlite_version_info', info), \
            mock.patch.object(dbapi2, 'sqlite_version', version):
        spec.loader.exec_module(module)
    return 'loaded'


for v in ['3.8.7', '3.8.10', '3.8.2', '3.9.0', '3.11.0']:
    case('fresh_import_' + v.replace('.', '_'), (lambda v=v: fresh_import(v)))
