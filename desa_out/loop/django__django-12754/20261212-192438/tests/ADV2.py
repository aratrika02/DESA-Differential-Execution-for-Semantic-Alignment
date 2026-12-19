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


def run():
    before = ProjectState()
    before.add_model(ModelState('testapp', 'Readable', [
        ('id', models.AutoField(primary_key=True)),
        ('title', models.CharField(max_length=200)),
    ]))
    after = ProjectState()
    after.add_model(ModelState('testapp', 'Readable', [('id', models.AutoField(primary_key=True))]))
    after.add_model(ModelState('testapp', 'Book', [
        ('readable_ptr', models.OneToOneField('testapp.Readable', models.CASCADE, parent_link=True, primary_key=True)),
        ('title', models.CharField(max_length=200)),
    ], options={
        'unique_together': {('title',)},
        'index_together': {('title',)},
        'indexes': [models.Index(fields=['title'], name='book_title_idx')],
    }, bases=('testapp.readable',)))
    changes = MigrationAutodetector(before, after)._detect_changes()
    state = before.clone()
    state.apps.get_model('testapp', 'Readable')
    for migration in changes['testapp']:
        state = migration.mutate_state(state)
    readable = state.apps.get_model('testapp', 'Readable')
    book = state.apps.get_model('testapp', 'Book')
    return {
        'readable': sorted(f.name for f in readable._meta.local_fields if f.name == 'title'),
        'book': sorted(f.name for f in book._meta.local_fields if f.name == 'title'),
        'unique_together': [list(t) for t in book._meta.unique_together],
        'index_together': [list(t) for t in book._meta.index_together],
        'indexes': sorted(i.name for i in book._meta.indexes),
    }


case('owners_with_options', lambda: run())
