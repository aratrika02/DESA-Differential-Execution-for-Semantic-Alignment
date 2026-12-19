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


def removal_operations():
    before = ProjectState()
    before.add_model(ModelState('testapp', 'Readable', [
        ('id', models.AutoField(primary_key=True)), ('title', models.CharField(max_length=200)),
    ]))
    after = ProjectState()
    after.add_model(ModelState('testapp', 'Readable', [('id', models.AutoField(primary_key=True))]))
    changes = MigrationAutodetector(before, after)._detect_changes()
    return [[type(op).__name__, op.model_name.lower(), op.name]
            for migration in changes['testapp'] for op in migration.operations]


case('removal_operations', lambda: removal_operations())
