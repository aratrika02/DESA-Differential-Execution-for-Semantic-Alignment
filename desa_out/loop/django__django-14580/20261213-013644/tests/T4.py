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


def round_trip(**kwargs):
    migration = migrations.Migration('0001_initial', 'testapp')
    migration.operations = [migrations.CreateModel('PlainModel', [], **kwargs)]
    namespace = {}
    exec(MigrationWriter(migration).as_string(), namespace)
    state = ProjectState()
    for operation in namespace['Migration'].operations:
        operation.state_forwards('testapp', state)
    return issubclass(state.apps.get_model('testapp', 'PlainModel'), models.Model)


case('omitted_bases', lambda: round_trip())
case('explicit_default_base', lambda: round_trip(bases=(models.Model,)))
