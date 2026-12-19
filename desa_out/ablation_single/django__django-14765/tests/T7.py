from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    MIGRATION_MODULES={'auth': None},
    USE_TZ=True,
)
django.setup()

from django.db import connection
from django.db.migrations.executor import MigrationExecutor

def executor_state():
    state = MigrationExecutor(connection)._create_project_state(with_applied_migrations=True)
    return {'includes_unmigrated_app': 'auth' in state.real_apps,
            'has_migrated_models': bool(state.models)}

case('executor_state', executor_state)
