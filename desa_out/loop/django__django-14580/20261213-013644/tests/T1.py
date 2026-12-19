from desa_obs import case, observe
import sys
import tempfile
from pathlib import Path

import django
from django.conf import settings


def generate_and_load():
    with tempfile.TemporaryDirectory(prefix='repro_migration_') as tmpdir:
        app = Path(tmpdir) / 'app'
        migration_dir = app / 'migrations'
        migration_dir.mkdir(parents=True)
        (app / '__init__.py').write_text('', encoding='utf-8')
        (migration_dir / '__init__.py').write_text('', encoding='utf-8')
        (app / 'models.py').write_text(
            'from django.db import models\n'
            'class MyField(models.TextField):\n'
            '    pass\n'
            'class MyBaseModel(models.Model):\n'
            '    class Meta:\n'
            '        abstract = True\n'
            'class MyMixin:\n'
            '    pass\n'
            'class MyModel(MyMixin, MyBaseModel):\n'
            '    name = MyField(primary_key=True)\n',
            encoding='utf-8',
        )
        sys.path.append(tmpdir)
        try:
            settings.configure(
                INSTALLED_APPS=['app'],
                DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
                USE_TZ=True,
            )
            django.setup()
            from django.core.management import call_command
            from django.db import models
            from django.db.migrations.state import ProjectState
            from app.models import MyField, MyMixin

            call_command('makemigrations', 'app', verbosity=0)
            path = migration_dir / '0001_initial.py'
            namespace = {'__name__': 'app.migrations.0001_initial'}
            exec(compile(path.read_text(encoding='utf-8'), str(path), 'exec'), namespace)
            state = ProjectState()
            for operation in namespace['Migration'].operations:
                operation.state_forwards('app', state)
            historical = state.apps.get_model('app', 'MyModel')
            pk = historical._meta.pk
            return {
                'inherits_mixin': issubclass(historical, MyMixin),
                'inherits_model': issubclass(historical, models.Model),
                'custom_primary_key': pk.name == 'name' and type(pk) is MyField,
            }
        finally:
            sys.path.remove(tmpdir)


case('generated_migration', lambda: generate_and_load())
