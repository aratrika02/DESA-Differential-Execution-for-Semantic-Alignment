from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    AUTH_USER_MODEL='auth.User',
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
    state.add_model(ModelState('auth', 'User', [('id', models.AutoField(primary_key=True))],
                               options={'swappable': 'AUTH_USER_MODEL'}))
    return state


def run():
    before = project(models.UUIDField(null=True, blank=True))
    after = project(models.ForeignKey(settings.AUTH_USER_MODEL, models.SET_NULL, null=True, blank=True))
    changes = MigrationAutodetector(before, after)._detect_changes()
    deps = {tuple(dep) for m in changes['testapp1'] for dep in m.dependencies}
    observe('dependency_keys', [list(dep) for dep in sorted(deps)])


case('alter_to_swappable_user_fk', lambda: run())
