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


def plan_is_safe():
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
    ], bases=('testapp.readable',)))
    generated = MigrationAutodetector(before, after)._detect_changes()['testapp']
    operations = [op for migration in generated for op in migration.operations]
    removal = [i for i, op in enumerate(operations) if isinstance(op, RemoveField)
               and op.model_name.lower() == 'readable' and op.name == 'title']
    creation = [i for i, op in enumerate(operations) if isinstance(op, CreateModel)
                and op.name.lower() == 'book' and 'title' in dict(op.fields)]
    if len(operations) == 2 and removal and creation:
        return removal[0] < creation[0]
    state = before.clone()
    state.apps.get_model('testapp', 'Readable')
    for migration in generated:
        for op in migration.operations:
            op.state_forwards(migration.app_label, state)
            state.apps.get_model('testapp', 'Readable')
    readable = state.apps.get_model('testapp', 'Readable')
    book = state.apps.get_model('testapp', 'Book')
    return (issubclass(book, readable) and book._meta.get_field('title').model is book
            and not any(f.name == 'title' for f in readable._meta.local_fields))


case('safe_plan', lambda: plan_is_safe())
