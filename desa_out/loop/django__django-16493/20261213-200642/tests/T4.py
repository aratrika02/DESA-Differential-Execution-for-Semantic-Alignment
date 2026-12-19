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

from django.core.files.storage import FileSystemStorage, default_storage
from django.db import models
from django.db.migrations import Migration
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.graph import MigrationGraph
from django.db.migrations.state import ModelState, ProjectState

selected_storage = default_storage


def get_storage():
    return selected_storage


def make_state(storage):
    global selected_storage
    selected_storage = storage
    state = ProjectState()
    state.add_model(ModelState('uploads', 'Document', [
        ('id', models.AutoField(primary_key=True)),
        ('file', models.FileField(storage=get_storage)),
    ]))
    return state


def detect_operations():
    old_state = make_state(FileSystemStorage(location='/media/other'))
    new_state = make_state(default_storage)
    graph = MigrationGraph()
    graph.add_node(('uploads', '0001_initial'), Migration('0001_initial', 'uploads'))
    changes = MigrationAutodetector(old_state, new_state).changes(graph)
    return sorted(type(op).__name__ for migrations in changes.values()
                  for migration in migrations for op in migration.operations)


case('migration_operation_names', lambda: detect_operations())
