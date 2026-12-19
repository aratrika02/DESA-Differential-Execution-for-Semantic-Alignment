from desa_obs import case, observe
import django
from django.conf import settings
settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
django.setup()

from django.db import models
from django.db.migrations import RemoveField
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.state import ModelState, ProjectState


def build():
    before = ProjectState()
    before.add_model(ModelState('testapp', 'Readable', [
        ('id', models.AutoField(primary_key=True)),
        ('title', models.CharField(max_length=200)),
    ]))
    after = ProjectState()
    after.add_model(ModelState('testapp', 'Readable', [('id', models.AutoField(primary_key=True))]))
    after.add_model(ModelState('otherapp', 'Book', [
        ('readable_ptr', models.OneToOneField('testapp.Readable', models.CASCADE, parent_link=True, primary_key=True)),
        ('title', models.CharField(max_length=200)),
    ], bases=('testapp.readable',)))
    changes = MigrationAutodetector(before, after)._detect_changes()
    return before, changes


def depends():
    before, changes = build()
    names = {m.name for m in changes['testapp']
             if any(isinstance(op, RemoveField) for op in m.operations)}
    return any(d[0] == 'testapp' and d[1] in names
               for m in changes['otherapp'] for d in m.dependencies)


def owners():
    before, changes = build()
    names = {m.name for m in changes['testapp']
             if any(isinstance(op, RemoveField) for op in m.operations)}
    dep = any(d[0] == 'testapp' and d[1] in names
              for m in changes['otherapp'] for d in m.dependencies)
    order = (changes['testapp'] + changes['otherapp']) if dep else (changes['otherapp'] + changes['testapp'])
    state = before.clone()
    state.apps.get_model('testapp', 'Readable')
    for m in order:
        state = m.mutate_state(state)
    readable = state.apps.get_model('testapp', 'Readable')
    book = state.apps.get_model('otherapp', 'Book')
    return {
        'readable_has_title': any(f.name == 'title' for f in readable._meta.local_fields),
        'book_has_title': any(f.name == 'title' for f in book._meta.local_fields),
    }


case('depends_on_removal', lambda: depends())
case('final_owners', lambda: owners())
