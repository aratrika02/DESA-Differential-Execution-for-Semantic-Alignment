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
        ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)),
        ('text', models.CharField(max_length=100)),
        ('another_app', field),
    ]))
    state.add_model(ModelState('testapp2', 'App2', [
        ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)),
        ('text', models.CharField(max_length=100)),
    ]))
    return state


def run():
    before = project(models.UUIDField(null=True, blank=True))
    after = project(models.ForeignKey('testapp2.App2', models.SET_NULL, null=True, blank=True))
    changes = MigrationAutodetector(before, after)._detect_changes()
    observe('dependency_apps', sorted({dep[0] for migration in changes['testapp1'] for dep in migration.dependencies}))


case('uuid_to_cross_app_fk', lambda: run())
