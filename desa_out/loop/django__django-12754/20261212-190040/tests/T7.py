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


def retained_fields():
    return [('id', models.AutoField(primary_key=True)), ('edition', models.IntegerField())]


def options_first():
    before = ProjectState()
    before.add_model(ModelState('testapp', 'Readable', retained_fields() + [
        ('title', models.CharField(max_length=200)),
    ], options={'unique_together': {('title', 'edition')},
                'index_together': {('title', 'edition')}}))
    after = ProjectState()
    after.add_model(ModelState('testapp', 'Readable', retained_fields()))
    changes = MigrationAutodetector(before, after)._detect_changes()
    kinds = [type(op).__name__ for migration in changes['testapp'] for op in migration.operations]
    return max(kinds.index('AlterUniqueTogether'), kinds.index('AlterIndexTogether')) < kinds.index('RemoveField')


case('options_updated_before_removal', lambda: options_first())
