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


def real_model_from_loader():
    state = MigrationLoader(connection).project_state()
    return state.apps.get_model('auth', 'Permission')._meta.label


case('loader_real_model', lambda: real_model_from_loader())
