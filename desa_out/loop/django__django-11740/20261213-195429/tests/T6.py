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


def project(extra_fields):
    state = ProjectState()
    state.add_model(ModelState('testapp1', 'App1', [('id', models.UUIDField(primary_key=True))] + extra_fields))
    state.add_model(ModelState('testapp2', 'App2', [('id', models.UUIDField(primary_key=True))]))
    return state


def run():
    before = project([])
    after = project([('new_fk', models.ForeignKey('testapp2.App2', models.SET_NULL, null=True, blank=True))])
    changes = MigrationAutodetector(before, after)._detect_changes()
    deps = {tuple(dep) for m in changes['testapp1'] for dep in m.dependencies}
    observe('dependency_keys', [list(dep) for dep in sorted(deps)])


case('add_cross_app_fk', lambda: run())
