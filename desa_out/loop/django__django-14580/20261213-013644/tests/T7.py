from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import migrations
from django.db.migrations.state import ProjectState
from django.db.migrations.writer import MigrationWriter


class MyMixin:
    pass


def round_trip():
    migration = migrations.Migration('0001_initial', 'testapp')
    migration.operations = [
        migrations.CreateModel('Parent', []),
        migrations.CreateModel('Child', [], bases=(MyMixin, 'testapp.parent')),
    ]
    namespace = {}
    exec(MigrationWriter(migration).as_string(), namespace)
    state = ProjectState()
    for operation in namespace['Migration'].operations:
        operation.state_forwards('testapp', state)
    child = state.apps.get_model('testapp', 'Child')
    parent = state.apps.get_model('testapp', 'Parent')
    return {
        'inherits_mixin': issubclass(child, MyMixin),
        'inherits_historical_parent': issubclass(child, parent),
    }


case('mixin_and_historical_parent', lambda: round_trip())
