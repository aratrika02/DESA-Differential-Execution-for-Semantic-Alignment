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


def author_state():
    return ModelState('testapp', 'Author', [('id', models.AutoField(primary_key=True))])


def run():
    before = ProjectState()
    before.add_model(author_state())
    before.add_model(ModelState('testapp', 'Readable', [
        ('id', models.AutoField(primary_key=True)),
        ('author', models.ForeignKey('testapp.Author', models.CASCADE)),
    ]))
    after = ProjectState()
    after.add_model(author_state())
    after.add_model(ModelState('testapp', 'Readable', [('id', models.AutoField(primary_key=True))]))
    after.add_model(ModelState('testapp', 'Book', [
        ('readable_ptr', models.OneToOneField('testapp.Readable', models.CASCADE, parent_link=True, primary_key=True)),
        ('author', models.ForeignKey('testapp.Author', models.CASCADE)),
    ], bases=('testapp.readable',)))
    changes = MigrationAutodetector(before, after)._detect_changes()
    state = before.clone()
    state.apps.get_model('testapp', 'Readable')
    for migration in changes['testapp']:
        state = migration.mutate_state(state)
    readable = state.apps.get_model('testapp', 'Readable')
    book = state.apps.get_model('testapp', 'Book')
    return {
        'readable': sorted(f.name for f in readable._meta.local_fields if f.name == 'author'),
        'book': sorted(f.name for f in book._meta.local_fields if f.name == 'author'),
    }


case('fk_owners', lambda: run())
