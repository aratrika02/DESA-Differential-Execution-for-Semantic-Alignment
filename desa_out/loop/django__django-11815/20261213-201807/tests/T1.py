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

    def __str__(self):
        return self.name

case('field_source', lambda: MigrationWriter.serialize(models.CharField(default=Status.GOOD, max_length=128))[0])
