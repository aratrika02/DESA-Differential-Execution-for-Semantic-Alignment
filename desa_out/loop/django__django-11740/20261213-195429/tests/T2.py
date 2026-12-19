from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
django.setup()

from django.db import models
from django.db.migrations import CreateModel, Migration
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.graph import MigrationGraph
from django.db.migrations.state import ModelState, ProjectState


def source_state(field):
    state = ProjectState()
    state.add_model(ModelState('testapp1', 'App1', [
        ('id', models.UUIDField(primary_key=True)), ('another_app', field),
    ]))
    return state


def run():
    pending = Migration('0001_initial', 'testapp2')
    pending.operations = [CreateModel('App2', [('id', models.UUIDField(primary_key=True))])]
    target_key = (pending.app_label, pending.name)
    graph = MigrationGraph()
    graph.add_node(target_key, pending)

    before = pending.mutate_state(source_state(models.UUIDField(null=True, blank=True)))
    after = pending.mutate_state(source_state(models.ForeignKey(
        'testapp2.App2', models.SET_NULL, null=True, blank=True,
    )))
    changes = MigrationAutodetector(before, after)._detect_changes(graph=graph)
    generated = {(m.app_label, m.name): m for group in changes.values() for m in group}
    for key, migration in generated.items():
        graph.add_node(key, migration)
    for key, migration in generated.items():
        for app, name in migration.dependencies:
            parent = graph.root_nodes(app)[0] if name == '__first__' else (app, name)
            graph.add_dependency(migration, key, parent)

    last = changes['testapp1'][-1]
    state = source_state(models.UUIDField(null=True, blank=True))
    migrations = dict(generated)
    migrations[target_key] = pending
    for key in graph.forwards_plan((last.app_label, last.name)):
        if key[0] == 'testapp1':
            state.apps.get_model('testapp1', 'App1')
        state = migrations[key].mutate_state(state, preserve=False)
    field = state.apps.get_model('testapp1', 'App1')._meta.get_field('another_app')
    return field.related_fields[0][1].model._meta.label_lower


case('resolve_fk_after_plan', lambda: run())
