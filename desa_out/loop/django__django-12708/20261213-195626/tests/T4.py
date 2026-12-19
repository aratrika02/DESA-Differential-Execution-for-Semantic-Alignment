from desa_obs import case, observe
import sqlite3
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import connection, migrations, models
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.graph import MigrationGraph
from django.db.migrations.state import ModelState, ProjectState

class Pony(models.Model):
    name = models.CharField(max_length=10)
    weight = models.IntegerField()

    class Meta:
        app_label = 'repro'
        db_table = 'pony'
        unique_together = [('name', 'weight')]
        index_together = [('name', 'weight')]

def pair_constraints():
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, 'pony')
    return {name: c for name, c in constraints.items() if c['columns'] == ['name', 'weight']}

def refactor():
    with connection.schema_editor() as editor:
        editor.create_model(Pony)
    legacy_name, = [name for name, c in pair_constraints().items() if c['index'] and not c['unique']]
    before = ProjectState()
    before.add_model(ModelState.from_model(Pony))
    target = before.clone()
    options = target.models['repro', 'pony'].options
    options.pop('index_together')
    options['indexes'] = [models.Index(fields=['name', 'weight'], name=legacy_name)]
    graph = MigrationGraph()
    graph.add_node(('repro', '0001_initial'), migrations.Migration('0001_initial', 'repro'))
    changes = MigrationAutodetector(before, target).changes(graph)
    created = []

    def authorize(action, name, table, database, source):
        if action == sqlite3.SQLITE_CREATE_INDEX and name == legacy_name and table == 'pony':
            created.append(name)
        return sqlite3.SQLITE_OK

    state = before
    raw_connection = connection.connection
    raw_connection.set_authorizer(authorize)
    try:
        for migration in changes.get('repro', []):
            with connection.schema_editor() as editor:
                state = migration.apply(state, editor)
    finally:
        raw_connection.set_authorizer(None)
        observe('equivalent_index_created', bool(created))
    meta = state.apps.get_model('repro', 'Pony')._meta
    final = pair_constraints()
    plain_names = {name for name, c in final.items() if c['index'] and not c['unique']}
    return (not created and not meta.index_together
            and any(i.name == legacy_name and list(i.fields) == ['name', 'weight'] for i in meta.indexes)
            and plain_names == {legacy_name} and any(c['unique'] for c in final.values()))

case('refactored_without_recreating', lambda: refactor())
