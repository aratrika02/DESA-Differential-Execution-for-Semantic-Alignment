from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import migrations, models
from django.db.migrations.state import ProjectState
from django.db.migrations.writer import MigrationWriter


class MyMixin:
    pass


def round_trip():
    migration = migrations.Migration('0001_initial', 'testapp')
    migration.operations = [migrations.CreateModel(
        'MyModel', [('name', models.TextField(primary_key=True))],
        bases=(MyMixin, models.Model),
    )]
    namespace = {}
    exec(MigrationWriter(migration).as_string(), namespace)
    state = ProjectState()
    for operation in namespace['Migration'].operations:
        operation.state_forwards('testapp', state)
    historical = state.apps.get_model('testapp', 'MyModel')
    pk = historical._meta.pk
    return {
        'inherits_mixin': issubclass(historical, MyMixin),
        'inherits_model': issubclass(historical, models.Model),
        'text_primary_key': pk.name == 'name' and type(pk) is models.TextField,
    }


case('mixed_bases_with_builtin_field', lambda: round_trip())
