from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import connection, models


class Gadget(models.Model):
    name = models.CharField(max_length=10)
    weight = models.IntegerField()

    class Meta:
        app_label = 'adv1'


def setup():
    with connection.schema_editor() as editor:
        editor.create_model(Gadget)
    with connection.schema_editor() as editor:
        editor.alter_index_together(Gadget, [], [('name', 'weight')])
    with connection.schema_editor() as editor:
        editor.alter_unique_together(Gadget, [], [('name', 'weight')])


def state():
    with connection.cursor() as cursor:
        cons = connection.introspection.get_constraints(cursor, Gadget._meta.db_table)
    pair = [c for c in cons.values() if c['columns'] == ['name', 'weight']]
    return {'plain_index': any(c['index'] and not c['unique'] for c in pair),
            'unique': any(c['unique'] for c in pair)}


def remove():
    with connection.schema_editor() as editor:
        editor.alter_index_together(Gadget, [('name', 'weight')], [])


case('setup', setup)
case('before_state', state)
case('remove_index_together', remove)
case('after_state', state)
