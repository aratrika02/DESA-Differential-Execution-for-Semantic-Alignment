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

def has_plain_index():
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, Pony._meta.db_table)
    return any(c['columns'] == ['name', 'weight'] and c['index'] and not c['unique'] for c in constraints.values())

def round_trip():
    before = ProjectState()
    before.add_model(ModelState.from_model(Pony))
    operation = migrations.AlterIndexTogether('Pony', {('name', 'weight')})
    after = before.clone()
    operation.state_forwards('repro', after)
    with connection.schema_editor() as editor:
        editor.create_model(before.apps.get_model('repro', 'Pony'))
    initial = has_plain_index()
    with connection.schema_editor() as editor:
        operation.database_forwards('repro', editor, before, after)
    added = has_plain_index()
    with connection.schema_editor() as editor:
        operation.database_backwards('repro', editor, after, before)
    return [initial, added, has_plain_index()]

case('plain_index_round_trip', lambda: round_trip())
