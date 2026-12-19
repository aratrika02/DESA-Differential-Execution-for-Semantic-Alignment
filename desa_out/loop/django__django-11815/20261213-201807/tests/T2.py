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

def replay():
    global Status
    original = Status
    source, imports = MigrationWriter.serialize(models.CharField(default=Status.GOOD, max_length=128))
    try:
        # Keep the import path and member names, but give them translated labels.
        Status = enum.Enum('Status', {'GOOD': _('Bien'), 'BAD': _('Mal')}, module=__name__, qualname='Status')
        Status.__str__ = original.__str__
        scope = {}
        exec('\n'.join(sorted(imports)), scope)
        return eval(source, scope).default is Status.GOOD
    finally:
        Status = original

case('replay_with_changed_labels', lambda: replay())
