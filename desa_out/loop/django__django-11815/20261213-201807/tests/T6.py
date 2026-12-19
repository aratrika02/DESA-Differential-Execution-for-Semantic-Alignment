from desa_obs import case, observe
import enum
from django.conf import settings

settings.configure(
    USE_I18N=True,
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
import django
django.setup()
from django.db.migrations.writer import MigrationWriter

class Perm(enum.Flag):
    R = 1
    W = 2

def round_trip(member):
    source, imports = MigrationWriter.serialize(member)
    scope = {}
    exec('\n'.join(sorted(imports)), scope)
    return eval(source, scope) == member

case('composite_round_trip', lambda: round_trip(Perm.R | Perm.W))
