from desa_obs import case, observe
from django.conf import settings
settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.db import migrations, models
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.graph import MigrationGraph
from django.db.migrations.questioner import MigrationQuestioner
from django.db.migrations.state import ModelState, ProjectState


def run():
    after = ProjectState()
    after.add_model(ModelState('testapp', 'Author', [('id', models.AutoField(primary_key=True))]))
    before = after.clone()
    before.add_model(ModelState('otherapp', 'Book', [
        ('id', models.AutoField(primary_key=True)),
        ('authors', models.ManyToManyField('testapp.Author', through='otherapp.Attribution')),
    ]))
    before.add_model(ModelState('otherapp', 'Attribution', [
        ('id', models.AutoField(primary_key=True)),
        ('book', models.ForeignKey('otherapp.Book', models.CASCADE)),
        ('author', models.ForeignKey('testapp.Author', models.CASCADE)),
    ]))
    changes = MigrationAutodetector(before, after, MigrationQuestioner({'ask_initial': True})).changes(MigrationGraph())
    ops = [op for migration in changes['otherapp'] for op in migration.operations]
    field = next(i for i, op in enumerate(ops) if isinstance(op, migrations.RemoveField) and op.model_name == 'book' and op.name == 'authors')
    through = next(i for i, op in enumerate(ops) if isinstance(op, migrations.DeleteModel) and op.name == 'Attribution')
    return field < through


case('field_removed_first', lambda: run())
