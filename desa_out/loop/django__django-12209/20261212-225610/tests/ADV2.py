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


class SosSample(models.Model):
    id = models.UUIDField(primary_key=True, default=lambda: UUID(int=1))
    name = models.CharField(blank=True, max_length=100)

    class Meta:
        app_label = 'repro'
        select_on_save = True


class UfSample(models.Model):
    id = models.UUIDField(primary_key=True, default=lambda: UUID(int=1))
    name = models.CharField(blank=True, max_length=100)

    class Meta:
        app_label = 'repro'


with connection.schema_editor() as editor:
    editor.create_model(SosSample)
    editor.create_model(UfSample)

key = UUID(int=2)
case('create_sos', lambda: SosSample.objects.create(id=key, name='orig'))
case('select_on_save_replace', lambda: SosSample(id=key, name='new').save())
case('select_on_save_names', lambda: list(SosSample.objects.filter(pk=key).values_list('name', flat=True)))

case('create_uf', lambda: UfSample.objects.create(id=key, name='orig'))
case('update_fields_replace', lambda: UfSample(id=key, name='new').save(update_fields=['name']))
case('update_fields_names', lambda: list(UfSample.objects.filter(pk=key).values_list('name', flat=True)))
