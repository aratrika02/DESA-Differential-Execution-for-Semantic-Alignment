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
    after.add_model(ModelState('testapp', 'Author', [
        ('id', models.AutoField(primary_key=True)),
        ('publishers', models.ManyToManyField('testapp.Publisher', through='Contract')),
    ]))
    after.add_model(ModelState('testapp', 'Publisher', [('id', models.AutoField(primary_key=True))]))
    after.add_model(ModelState('testapp', 'Contract', [
        ('id', models.AutoField(primary_key=True)),
        ('author', models.ForeignKey('testapp.Author', models.CASCADE)),
        ('publisher', models.ForeignKey('testapp.Publisher', models.CASCADE)),
    ]))
    changes = MigrationAutodetector(ProjectState(), after, MigrationQuestioner({'ask_initial': True})).changes(MigrationGraph())
    ops = [op for migration in changes['testapp'] for op in migration.operations]
    field = next(i for i, op in enumerate(ops) if isinstance(op, migrations.AddField) and op.model_name == 'author' and op.name == 'publishers')
    models_created = {op.name for op in ops[:field] if isinstance(op, migrations.CreateModel)}
    return {'Author', 'Publisher', 'Contract'} <= models_created


case('models_before_field', lambda: run())
