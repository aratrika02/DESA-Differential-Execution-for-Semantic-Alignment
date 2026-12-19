from desa_obs import case, observe
import functools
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


case('partial_keyword_round_trip', lambda: rt(functools.partial(dict, base=models.Model)).keywords['base'] is models.Model)
case('partial_positional_round_trip', lambda: rt(functools.partial(tuple, [models.Model])).args[0][0] is models.Model)
case('partial_plain_round_trip', lambda: rt(functools.partial(int, base=2))('10'))
