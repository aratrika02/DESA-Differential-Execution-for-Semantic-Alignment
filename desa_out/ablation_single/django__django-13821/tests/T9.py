from desa_obs import case, observe
from sqlite3 import dbapi2

import django
from django.conf import settings

settings.configure(
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=[],
    USE_TZ=True,
)
django.setup()

from django.db import connection, models


class Item(models.Model):
    payload = models.JSONField()

    class Meta:
        app_label = 'probe'


def deny_json(action, arg1, arg2, database, trigger):
    if action == dbapi2.SQLITE_FUNCTION and (arg2 or '').lower().startswith('json'):
        return dbapi2.SQLITE_DENY
    return dbapi2.SQLITE_OK


def check_field():
    connection.ensure_connection()
    raw_connection = connection.connection
    raw_connection.set_authorizer(deny_json)
    try:
        field = Item._meta.get_field('payload')
        return [error.id for error in field.check(databases=['default'])]
    finally:
        raw_connection.set_authorizer(None)


case('json_field_checks_without_json', lambda: check_field())
