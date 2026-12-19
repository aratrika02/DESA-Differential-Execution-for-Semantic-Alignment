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

named_index = 'pony_named_idx'

class Pony(models.Model):
    name = models.CharField(max_length=10)
    weight = models.IntegerField()

    class Meta:
        app_label = 'probe2'
        unique_together = [('name', 'weight')]
        index_together = [('name', 'weight')]
        indexes = [models.Index(fields=['name', 'weight'], name=named_index)]

def create_table():
    with connection.schema_editor() as editor:
        editor.create_model(Pony)

def remove_legacy_index():
    with connection.schema_editor() as editor:
        editor.alter_index_together(Pony, Pony._meta.index_together, [])

def inspect_pair():
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, Pony._meta.db_table)
    pair = {name: c for name, c in constraints.items() if c['columns'] == ['name', 'weight']}
    plain = {name for name, c in pair.items() if c['index'] and not c['unique']}
    observe('other_plain_indexes', len(plain - {named_index}))
    observe('named_index_remains', named_index in plain)
    observe('uniqueness_remains', any(c['unique'] for c in pair.values()))

case('create_table', lambda: create_table())
case('remove_legacy_index', lambda: remove_legacy_index())
case('inspect_pair', lambda: inspect_pair())
