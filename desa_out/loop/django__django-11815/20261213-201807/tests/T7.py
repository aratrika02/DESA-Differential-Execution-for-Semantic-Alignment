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

class AliasEnum(enum.Enum):
    A = 1
    B = 1

def round_trip(member):
    source, imports = MigrationWriter.serialize(member)
    scope = {}
    exec('\n'.join(sorted(imports)), scope)
    return eval(source, scope) is member

case('alias_round_trip', lambda: round_trip(AliasEnum.B))
