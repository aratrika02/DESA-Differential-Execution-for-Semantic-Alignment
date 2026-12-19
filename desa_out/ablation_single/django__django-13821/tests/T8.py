from desa_obs import case, observe
from sqlite3 import dbapi2
from unittest import mock

import django
from django.conf import settings

settings.configure(
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=[],
    USE_TZ=True,
)


def read_features():
    with mock.patch.object(dbapi2, 'sqlite_version_info', (3, 20, 0)), \
            mock.patch.object(dbapi2, 'sqlite_version', '3.20.0'):
        django.setup()
        from django.db import connection
        features = connection.features
        observe('partial_index_functions', features.supports_functions_in_partial_indexes)
        observe('pragma_foreign_key_check', features.supports_pragma_foreign_key_check)
        observe('over_clause', features.supports_over_clause)


case('features_on_3_20_0', lambda: read_features())
