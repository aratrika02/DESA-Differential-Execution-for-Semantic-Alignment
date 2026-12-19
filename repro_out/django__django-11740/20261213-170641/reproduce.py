"""Reproduce: changing a UUIDField to a ForeignKey generates an AlterField
operation without a dependency on the app of the referenced model, so applying
the migration before the referenced model exists fails with
ValueError: Related model 'testapp2.App2' cannot be resolved.
"""
import uuid

import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
django.setup()

from django.db import models
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.questioner import MigrationQuestioner
from django.db.migrations.state import ModelState, ProjectState


def app1_state(another_app):
    return ModelState('testapp1', 'App1', [
        ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)),
        ('text', models.CharField(max_length=100)),
        ('another_app', another_app),
    ])


def app2_state():
    return ModelState('testapp2', 'App2', [
        ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)),
        ('text', models.CharField(max_length=100)),
    ])


# Before: another_app is a plain UUIDField.
before = ProjectState()
before.add_model(app1_state(models.UUIDField(null=True, blank=True)).clone())
before.add_model(app2_state().clone())

# After: another_app is a ForeignKey to testapp2.App2.
after = ProjectState()
after.add_model(app1_state(models.ForeignKey(
    'testapp2.App2', null=True, blank=True, on_delete=models.SET_NULL,
)).clone())
after.add_model(app2_state().clone())

changes = MigrationAutodetector(
    before, after, MigrationQuestioner({'ask_not_null_alteration': 'NOT_PROVIDED'}),
)._detect_changes()

print('Generated migrations:')
for app_label, migrations in changes.items():
    for migration in migrations:
        print('  %s.%s dependencies=%r' % (app_label, migration.name, migration.dependencies))
        for operation in migration.operations:
            print('    %s' % operation.describe())

migration = changes['testapp1'][0]
depends_on_testapp2 = any(dep[0] == 'testapp2' for dep in migration.dependencies)
print('testapp1 migration depends on testapp2: %r' % depends_on_testapp2)

if depends_on_testapp2:
    print('BUG_NOT_REPRODUCED')
else:
    # No dependency was recorded, so the testapp1 migration may be applied
    # before testapp2's migration: apply it to a state without testapp2.
    state = ProjectState()
    state.add_model(app1_state(models.UUIDField(null=True, blank=True)).clone())
    state.apps.get_model('testapp1', 'App1')  # render the state
    for operation in migration.operations:
        operation.state_forwards('testapp1', state)
    model = state.apps.get_model('testapp1', 'App1')
    field = model._meta.get_field('another_app')
    print('remote_field.model after AlterField: %r' % (field.remote_field.model,))
    try:
        field.related_fields
    except ValueError as exc:
        print('ValueError: %s' % exc)
    print('BUG_REPRODUCED')
# end
