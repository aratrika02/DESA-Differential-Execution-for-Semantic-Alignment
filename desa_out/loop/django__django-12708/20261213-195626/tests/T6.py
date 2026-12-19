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

def pair_schema():
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, Pony._meta.db_table)
    pair = [c for c in constraints.values() if c['columns'] == ['name', 'weight']]
    return {'plain_index': any(c['index'] and not c['unique'] for c in pair),
            'unique': any(c['unique'] for c in pair)}

def remove_unique():
    with connection.schema_editor() as editor:
        editor.create_model(Pony)
    observe('before_unique_removal', pair_schema())
    with connection.schema_editor() as editor:
        editor.alter_unique_together(Pony, Pony._meta.unique_together, [])
    return pair_schema()

case('after_unique_removal', lambda: remove_unique())
