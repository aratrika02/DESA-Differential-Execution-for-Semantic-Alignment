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


def apply_all(changes, state):
    pending = [(app, m) for app in sorted(changes) for m in changes[app]]
    applied = set()
    while pending:
        for i, (app, m) in enumerate(pending):
            deps = [d for d in m.dependencies
                    if d[0] in changes and d[1] not in ('__first__', '__latest__')]
            if all(d in applied for d in deps):
                state = m.mutate_state(state)
                applied.add((app, m.name))
                pending.pop(i)
                break
        else:
            raise RuntimeError('unresolvable dependencies')
    return state


def cross_app():
    before = ProjectState()
    before.add_model(ModelState('zapp', 'Readable', [
        ('id', models.AutoField(primary_key=True)),
        ('title', models.CharField(max_length=200)),
    ]))
    after = ProjectState()
    after.add_model(ModelState('zapp', 'Readable', [('id', models.AutoField(primary_key=True))]))
    after.add_model(ModelState('aapp', 'Book', [
        ('readable_ptr', models.OneToOneField('zapp.Readable', models.CASCADE, parent_link=True, primary_key=True)),
        ('title', models.CharField(max_length=200)),
    ], bases=('zapp.readable',)))
    changes = MigrationAutodetector(before, after)._detect_changes()
    state = before.clone()
    state.apps.get_model('zapp', 'Readable')
    state = apply_all(changes, state)
    readable = state.apps.get_model('zapp', 'Readable')
    book = state.apps.get_model('aapp', 'Book')
    return {
        'readable': sorted(f.name for f in readable._meta.local_fields if f.name == 'title'),
        'book': sorted(f.name for f in book._meta.local_fields if f.name == 'title'),
    }


case('cross_app_owners', lambda: cross_app())
