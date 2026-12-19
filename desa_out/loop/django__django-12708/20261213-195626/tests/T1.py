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

class Pony(models.Model):
    name = models.CharField(max_length=10)
    weight = models.IntegerField()

    class Meta:
        app_label = 'repro'
        unique_together = [('name', 'weight')]
        index_together = [('name', 'weight')]

def create_table():
    with connection.schema_editor() as editor:
        editor.create_model(Pony)

def remove_index():
    with connection.schema_editor() as editor:
        editor.alter_index_together(Pony, [('name', 'weight')], [])

def plain_index_count():
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, Pony._meta.db_table)
    return sum(1 for c in constraints.values() if c['columns'] == ['name', 'weight'] and c['index'] and not c['unique'])

case('create_table', lambda: create_table())
case('remove_index_together', lambda: remove_index())
case('plain_indexes_after', lambda: plain_index_count())
case('insert_first_pair', lambda: Pony.objects.create(name='A', weight=10).pk)
case('insert_duplicate_pair', lambda: Pony.objects.create(name='A', weight=10).pk)
