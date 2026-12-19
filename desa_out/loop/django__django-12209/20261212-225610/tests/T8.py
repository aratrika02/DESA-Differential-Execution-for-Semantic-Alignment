from desa_obs import case, observe
import sys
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
from django.db import connection, models

class Sample(models.Model):
    id = models.UUIDField(primary_key=True, default=lambda: UUID(int=1))
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(Sample)

key = UUID(int=2)
case('create_original', lambda: Sample.objects.create(pk=key, name='orig'))
case('force_update', lambda: Sample(pk=key, name='updated').save(force_update=True))
case('stored_names', lambda: list(Sample.objects.filter(pk=key).values_list('name', flat=True)))
