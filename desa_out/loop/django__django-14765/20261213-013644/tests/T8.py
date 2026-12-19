from desa_obs import case, observe

import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    MIGRATION_MODULES={'contenttypes': None, 'auth': None},
    USE_TZ=True,
)
django.setup()

from django.db import connection
from django.db.migrations.executor import MigrationExecutor


def real_model_from_executor():
    executor = MigrationExecutor(connection)
    state = executor.migrate(executor.loader.graph.leaf_nodes())
    return state.apps.get_model('contenttypes', 'ContentType')._meta.label


case('executor_real_model', lambda: real_model_from_executor())
