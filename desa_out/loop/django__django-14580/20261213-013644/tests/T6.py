from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db.migrations.writer import MigrationWriter


def round_trip():
    classes = [list, tuple, dict, set, frozenset, type(None)]
    expression, imports = MigrationWriter.serialize(classes)
    namespace = {}
    exec('\n'.join(sorted(imports)) + '\nresult = ' + expression, namespace)
    return namespace['result'] == classes


case('builtin_class_round_trip', lambda: round_trip())
