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


def replacement_operations():
    before = ProjectState()
    before.add_model(ModelState('testapp', 'Author', [
        ('id', models.AutoField(primary_key=True)), ('publisher_name', models.CharField(max_length=100)),
    ]))
    after = ProjectState()
    after.add_model(ModelState('testapp', 'Publisher', [('id', models.AutoField(primary_key=True))]))
    after.add_model(ModelState('testapp', 'Author', [
        ('id', models.AutoField(primary_key=True)),
        ('publisher', models.ForeignKey('testapp.Publisher', models.CASCADE, null=True)),
    ]))
    generated = MigrationAutodetector(before, after)._detect_changes()['testapp']
    return [[type(op).__name__, op.name] for migration in generated for op in migration.operations]


case('replacement_operations', lambda: replacement_operations())
