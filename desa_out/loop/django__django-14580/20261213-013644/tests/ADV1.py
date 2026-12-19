from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import models
from django.db.migrations.writer import MigrationWriter


def rt(value):
    expression, imports = MigrationWriter.serialize(value)
    namespace = {}
    exec('\n'.join(sorted(imports)) + '\nresult = ' + expression, namespace)
    return namespace['result']


case('dict_value_round_trip', lambda: rt({'base': models.Model})['base'] is models.Model)
case('dict_key_round_trip', lambda: rt({models.Model: 1})[models.Model] == 1)
case('dict_builtin_round_trip', lambda: rt({'a': list, 'b': dict}) == {'a': list, 'b': dict})
