from desa_obs import case, observe
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

sys.dont_write_bytecode = True
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=True,
)
django.setup()
from django.core.management import call_command
from django.db import IntegrityError, connection, models

class FixtureSample(models.Model):
    id = models.UUIDField(primary_key=True, default=lambda: UUID(int=1))
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'contenttypes'

with connection.schema_editor() as editor:
    editor.create_model(FixtureSample)

key = UUID(int=2)
row = FixtureSample.objects.filter(pk=key)
with TemporaryDirectory() as directory:
    fixture = Path(directory) / 'explicit_uuid.json'
    fixture.write_text(json.dumps([{'model': 'contenttypes.fixturesample', 'pk': str(key), 'fields': {'name': 'from fixture'}}]), encoding='utf-8')

    def load():
        try:
            call_command('loaddata', str(fixture), verbosity=0)
        except IntegrityError as exc:
            raise IntegrityError(str(exc).replace(directory, '<fixture_dir>')) from None

    case('first_load', lambda: load())
    case('after_first_load', lambda: list(row.values_list('name', flat=True)))
    case('local_edit', lambda: row.update(name='edited locally'))
    case('reload', lambda: load())
    case('after_reload', lambda: list(row.values_list('name', flat=True)))
