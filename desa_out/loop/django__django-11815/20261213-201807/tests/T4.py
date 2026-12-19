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
from django.db import models
from django.db.migrations.writer import MigrationWriter
from django.utils.translation import gettext_lazy as _

class Status(enum.Enum):
    GOOD = _('Good')
    BAD = _('Bad')

def round_trip():
    field = models.CharField(default=Status.GOOD, max_length=128, null=True, unique=True)
    source, imports = MigrationWriter.serialize(field)
    scope = {}
    exec('\n'.join(sorted(imports)), scope)
    restored = eval(source, scope)
    return {
        'is_char_field': type(restored) is models.CharField,
        'default_is_good': restored.default is Status.GOOD,
        'max_length': restored.max_length,
        'null': restored.null,
        'unique': restored.unique,
    }

case('restored_field', lambda: round_trip())
