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
        ('id', models.AutoField(primary_key=True)),
        ('others', field),
    ]))
    state.add_model(ModelState('testapp2', 'App2', [('id', models.AutoField(primary_key=True))]))
    state.add_model(ModelState('testapp3', 'App3', [('id', models.AutoField(primary_key=True))]))
    return state


def run():
    before = project(models.ManyToManyField('testapp2.App2'))
    after = project(models.ManyToManyField('testapp3.App3'))
    changes = MigrationAutodetector(before, after)._detect_changes()
    migrations = changes['testapp1']
    observe('dependency_apps', sorted({dep[0] for m in migrations for dep in m.dependencies}))
    observe('operation_types', [type(op).__name__ for m in migrations for op in m.operations])


case('m2m_retarget_other_app', lambda: run())
