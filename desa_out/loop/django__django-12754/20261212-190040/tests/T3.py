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


def moved_fields():
    return [('title', models.CharField(max_length=200)), ('page_count', models.PositiveIntegerField())]


def parent_fields():
    return [('id', models.AutoField(primary_key=True)), ('slug', models.SlugField())]


def field_owners():
    before = ProjectState()
    before.add_model(ModelState('testapp', 'Readable', parent_fields() + moved_fields()))
    after = ProjectState()
    after.add_model(ModelState('testapp', 'Readable', parent_fields()))
    after.add_model(ModelState('testapp', 'Book', [
        ('readable_ptr', models.OneToOneField('testapp.Readable', models.CASCADE, parent_link=True, primary_key=True)),
    ] + moved_fields(), bases=('testapp.readable',)))
    changes = MigrationAutodetector(before, after)._detect_changes()
    state = before.clone()
    state.apps.get_model('testapp', 'Readable')
    for migration in changes['testapp']:
        state = migration.mutate_state(state)
    return {name: sorted(f.name for f in state.apps.get_model('testapp', name)._meta.local_fields
                         if f.name in ('title', 'page_count', 'slug'))
            for name in ('readable', 'book')}


case('field_owners', lambda: field_owners())
