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


def parent_fields():
    return [('id', models.AutoField(primary_key=True)), ('title', models.CharField(max_length=200))]


def inherit_title():
    before = ProjectState()
    before.add_model(ModelState('testapp', 'Readable', parent_fields() + [('obsolete', models.IntegerField())]))
    after = ProjectState()
    after.add_model(ModelState('testapp', 'Readable', parent_fields()))
    after.add_model(ModelState('testapp', 'Book', [
        ('readable_ptr', models.OneToOneField('testapp.Readable', models.CASCADE, parent_link=True, primary_key=True)),
    ], bases=('testapp.readable',)))
    changes = MigrationAutodetector(before, after)._detect_changes()
    state = before.clone()
    state.apps.get_model('testapp', 'Readable')
    for migration in changes['testapp']:
        state = migration.mutate_state(state)
    readable = state.apps.get_model('testapp', 'Readable')
    book = state.apps.get_model('testapp', 'Book')
    return {'title_owner': book._meta.get_field('title').model._meta.label_lower,
            'obsolete_still_on_parent': any(f.name == 'obsolete' for f in readable._meta.local_fields)}


case('inherited_title', lambda: inherit_title())
