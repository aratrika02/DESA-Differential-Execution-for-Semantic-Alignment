from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
django.setup()

from django.db import models
from django.db.migrations import CreateModel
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
    before = source_state(models.UUIDField(null=True, blank=True))
    after = source_state(models.ForeignKey('testapp2.App2', models.SET_NULL, null=True, blank=True))
    after.add_model(ModelState('testapp2', 'App2', [('id', models.UUIDField(primary_key=True))]))
    changes = MigrationAutodetector(before, after)._detect_changes()
    graph = MigrationGraph()
    migrations = {(m.app_label, m.name): m for group in changes.values() for m in group}
    for key, migration in migrations.items():
        graph.add_node(key, migration)
    for key, migration in migrations.items():
        for app, name in migration.dependencies:
            parent = (app, changes[app][0].name if name == '__first__' else name)
            graph.add_dependency(migration, key, parent)
    creators = {(m.app_label, m.name) for m in changes['testapp2']
                if any(isinstance(op, CreateModel) and op.name.lower() == 'app2' for op in m.operations)}
    last = changes['testapp1'][-1]
    prerequisites = graph.forwards_plan((last.app_label, last.name))[:-1]
    return any(key in creators for key in prerequisites)


case('creator_is_prerequisite', lambda: run())
