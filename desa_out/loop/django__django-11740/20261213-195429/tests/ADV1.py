from desa_obs import case, observe
import uuid
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
django.setup()

from django.db import models
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.state import ModelState, ProjectState


def project(field):
    state = ProjectState()
    state.add_model(ModelState('testapp1', 'App1', [
        ('id', models.UUIDField(primary_key=True, default=uuid.uuid4)),
        ('another_app', field),
    ]))
    state.add_model(ModelState('testapp2', 'App2', [
        ('id', models.UUIDField(primary_key=True, default=uuid.uuid4)),
    ]))
    return state


def run():
    before = project(models.UUIDField(null=True, blank=True))
    after = project(models.ForeignKey('testapp2.App2', models.CASCADE))
    changes = MigrationAutodetector(before, after)._detect_changes()
    migrations = changes['testapp1']
    observe('dependency_apps', sorted({dep[0] for m in migrations for dep in m.dependencies}))
    observe('operation_types', [type(op).__name__ for m in migrations for op in m.operations])


case('uuid_nullable_to_nonnull_fk', lambda: run())
