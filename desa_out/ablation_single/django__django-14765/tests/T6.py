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
from django.db.migrations.loader import MigrationLoader

def loaded_state():
    state = MigrationLoader(connection).project_state()
    return {'includes_unmigrated_app': 'auth' in state.real_apps,
            'includes_migrated_model': ('contenttypes', 'contenttype') in state.models}

case('loaded_state', loaded_state)
