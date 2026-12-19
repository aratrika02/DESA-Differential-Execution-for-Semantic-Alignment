from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    MEDIA_ROOT='/tmp/media',
    USE_TZ=True,
)
django.setup()

from django.core.files.storage import default_storage
from django.db import models
from django.db.migrations import Migration
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.graph import MigrationGraph
from django.db.migrations.state import ModelState, ProjectState


def get_storage():
    return default_storage


def make_state(field):
    state = ProjectState()
    state.add_model(ModelState('uploads', 'Document', [
        ('id', models.AutoField(primary_key=True)),
        ('file', field),
    ]))
    return state


def rendered_check():
    state = make_state(models.FileField(storage=get_storage))
    model = state.apps.get_model('uploads', 'Document')
    return model._meta.get_field('file').deconstruct()[3].get('storage') is get_storage


def alter_ops():
    old_state = make_state(models.FileField())
    new_state = make_state(models.FileField(storage=get_storage))
    graph = MigrationGraph()
    graph.add_node(('uploads', '0001_initial'), Migration('0001_initial', 'uploads'))
    changes = MigrationAutodetector(old_state, new_state).changes(graph)
    return sorted(type(op).__name__ for migrations in changes.values()
                  for migration in migrations for op in migration.operations)


case('rendered_model_keeps_callable', rendered_check)
case('plain_to_callable_ops', alter_ops)
