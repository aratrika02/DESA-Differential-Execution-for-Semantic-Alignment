from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
from sqlite3 import dbapi2
from unittest import mock
import django
from django.conf import settings

def probe():
    settings.configure(
        DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
        INSTALLED_APPS=[], USE_TZ=True,
    )
    real_connect = dbapi2.connect

    def unavailable(value):
        raise dbapi2.OperationalError('JSON function unavailable')

    def connect_without_usable_json(*args, **kwargs):
        conn = real_connect(*args, **kwargs)
        conn.create_function('JSON', 1, unavailable)
        return conn

    with mock.patch.object(dbapi2, 'connect', connect_without_usable_json):
        django.setup()
        from django.db import connection
        return connection.features.supports_json_field

case('json_supported_without_json_function', lambda: probe())
