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
        app_label = 'repro'
        index_together = [('name', 'weight')]
        indexes = [models.Index(fields=['name', 'weight'], name=named_index)]

def index_summary():
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, Pony._meta.db_table)
    names = {name for name, c in constraints.items() if c['columns'] == ['name', 'weight'] and c['index'] and not c['unique']}
    return {'named_present': named_index in names, 'other_indexes': len(names - {named_index})}

def round_trip():
    with connection.schema_editor() as editor:
        editor.create_model(Pony)
    before = index_summary()
    with connection.schema_editor() as editor:
        editor.alter_index_together(Pony, Pony._meta.index_together, [])
    removed = index_summary()
    with connection.schema_editor() as editor:
        editor.alter_index_together(Pony, [], Pony._meta.index_together)
    return [before, removed, index_summary()]

case('named_index_round_trip', lambda: round_trip())
