from desa_obs import case, observe
import django
from django.conf import settings
settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
django.setup()

from django.db import models
from django.db.migrations import CreateModel, RemoveField
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.state import ModelState, ProjectState


def a_fields():
    return [('id', models.AutoField(primary_key=True))]


def b_fields():
    return [('code', models.CharField(max_length=10, primary_key=True))]


def build():
    before = ProjectState()
    before.add_model(ModelState('testapp', 'A', a_fields() + [('title', models.CharField(max_length=200))]))
    before.add_model(ModelState('testapp', 'B', b_fields() + [('isbn', models.CharField(max_length=20))]))
    after = ProjectState()
    after.add_model(ModelState('testapp', 'A', a_fields()))
    after.add_model(ModelState('testapp', 'B', b_fields()))
    after.add_model(ModelState('testapp', 'Child', [
        ('a_ptr', models.OneToOneField('testapp.A', models.CASCADE, parent_link=True, primary_key=True)),
        ('b_ptr', models.OneToOneField('testapp.B', models.CASCADE, parent_link=True)),
        ('title', models.CharField(max_length=200)),
        ('isbn', models.CharField(max_length=20)),
    ], bases=('testapp.a', 'testapp.b')))
    changes = MigrationAutodetector(before, after)._detect_changes()
    return before, changes


def order():
    before, changes = build()
    ops = [op for m in changes['testapp'] for op in m.operations]
    rem = [i for i, op in enumerate(ops) if isinstance(op, RemoveField)]
    cre = [i for i, op in enumerate(ops) if isinstance(op, CreateModel) and op.name.lower() == 'child']
    return len(rem) == 2 and len(cre) == 1 and max(rem) < cre[0]


def owners():
    before, changes = build()
    state = before.clone()
    state.apps.get_model('testapp', 'A')
    for m in changes['testapp']:
        state = m.mutate_state(state)
    a = state.apps.get_model('testapp', 'A')
    b = state.apps.get_model('testapp', 'B')
    c = state.apps.get_model('testapp', 'Child')
    return {
        'a_has_title': any(f.name == 'title' for f in a._meta.local_fields),
        'b_has_isbn': any(f.name == 'isbn' for f in b._meta.local_fields),
        'child_has_title': any(f.name == 'title' for f in c._meta.local_fields),
        'child_has_isbn': any(f.name == 'isbn' for f in c._meta.local_fields),
    }


case('removals_before_create', lambda: order())
case('final_owners', lambda: owners())
