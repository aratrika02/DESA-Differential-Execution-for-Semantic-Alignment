from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import connection, migrations, models
from django.db.migrations.state import ModelState, ProjectState

class Pony(models.Model):
    name = models.CharField(max_length=10)
    weight = models.IntegerField()

    class Meta:
        app_label = 'repro'
        unique_together = [('name', 'weight')]
        index_together = [('name', 'weight')]

def apply_removal():
    before = ProjectState()
    before.add_model(ModelState.from_model(Pony))
    after = before.clone()
    operation = migrations.AlterIndexTogether('Pony', set())
    operation.state_forwards('repro', after)
    with connection.schema_editor() as editor:
        editor.create_model(before.apps.get_model('repro', 'Pony'))
    with connection.schema_editor() as editor:
        operation.database_forwards('repro', editor, before, after)

def schema_after():
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, Pony._meta.db_table)
    pair = [c for c in constraints.values() if c['columns'] == ['name', 'weight']]
    return {'plain_index': any(c['index'] and not c['unique'] for c in pair),
            'unique': any(c['unique'] for c in pair)}

case('apply_removal', lambda: apply_removal())
case('schema_after', lambda: schema_after())
