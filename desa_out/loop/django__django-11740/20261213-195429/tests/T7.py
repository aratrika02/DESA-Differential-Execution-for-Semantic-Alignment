from desa_obs import case, observe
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
        ('id', models.UUIDField(primary_key=True)), ('another_app', field),
    ]))
    state.add_model(ModelState('testapp2', 'App2', [('id', models.UUIDField(primary_key=True))]))
    return state


def run():
    before = project(models.UUIDField(null=True, blank=True))
    after = project(models.ForeignKey('testapp2.App2', models.SET_NULL, null=True, blank=True))
    changes = MigrationAutodetector(before, after)._detect_changes()
    state = project(models.UUIDField(null=True, blank=True))
    state.apps.get_model('testapp1', 'App1')
    for migration in changes['testapp1']:
        state = migration.mutate_state(state, preserve=False)
    field = state.apps.get_model('testapp1', 'App1')._meta.get_field('another_app')
    return [[local.name, remote.model._meta.label_lower, remote.name] for local, remote in field.related_fields]


case('related_fields_with_target_present', lambda: run())
