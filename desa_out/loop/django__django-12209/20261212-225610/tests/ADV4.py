from desa_obs import case, observe
import json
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
from django.core import serializers
from django.db import connection, models


class DefSample(models.Model):
    id = models.UUIDField(primary_key=True, default=lambda: UUID(int=1))
    name = models.CharField(blank=True, max_length=100)

    class Meta:
        app_label = 'contenttypes'


with connection.schema_editor() as editor:
    editor.create_model(DefSample)

key = UUID(int=2)


def deferred_save():
    data = json.dumps([{'model': 'contenttypes.defsample', 'pk': str(key), 'fields': {'name': 'from fixture'}}])
    for d in serializers.deserialize('json', data, handle_forward_references=True):
        d.save_deferred_fields()


case('create', lambda: DefSample.objects.create(id=key, name='orig'))
case('deferred_save', deferred_save)
case('names', lambda: list(DefSample.objects.filter(pk=key).values_list('name', flat=True)))
case('row_count', lambda: DefSample.objects.filter(pk=key).count())
