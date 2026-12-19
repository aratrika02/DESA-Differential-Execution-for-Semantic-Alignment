from desa_obs import case, observe
import django
from django.conf import settings
settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
django.setup()

from django.db import connection, models
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.state import ModelState, ProjectState


def migrate():
    before = ProjectState()
    before.add_model(ModelState('testapp', 'Readable', [
        ('id', models.AutoField(primary_key=True)), ('title', models.CharField(max_length=200)),
    ]))
    after = ProjectState()
    after.add_model(ModelState('testapp', 'Readable', [('id', models.AutoField(primary_key=True))]))
    after.add_model(ModelState('testapp', 'Book', [
        ('readable_ptr', models.OneToOneField('testapp.Readable', models.CASCADE, parent_link=True, primary_key=True)),
        ('title', models.CharField(max_length=200)),
    ], bases=('testapp.readable',)))
    generated = MigrationAutodetector(before, after)._detect_changes()['testapp']
    with connection.schema_editor() as editor:
        editor.create_model(before.apps.get_model('testapp', 'Readable'))
    state = before.clone()
    for migration in generated:
        with connection.schema_editor() as editor:
            state = migration.apply(state, editor)
    with connection.cursor() as cursor:
        return {
            name + '_has_title': any(column[0] == 'title' for column in
                connection.introspection.get_table_description(cursor, 'testapp_' + name))
            for name in ('readable', 'book')
        }


case('migrated_schema', lambda: migrate())
