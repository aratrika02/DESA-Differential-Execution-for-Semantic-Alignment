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
    def __str__(self):
        return 'mixin wins'


def round_trip():
    migration = migrations.Migration('0001_initial', 'testapp')
    migration.operations = [migrations.CreateModel('MyModel', [], bases=(MyMixin, models.Model))]
    namespace = {}
    exec(MigrationWriter(migration).as_string(), namespace)
    state = ProjectState()
    for operation in namespace['Migration'].operations:
        operation.state_forwards('testapp', state)
    historical = state.apps.get_model('testapp', 'MyModel')
    return {
        'is_model': issubclass(historical, models.Model),
        'has_mixin': issubclass(historical, MyMixin),
        'mixin_method': str(historical()),
    }


case('fieldless_mixed_bases', lambda: round_trip())
