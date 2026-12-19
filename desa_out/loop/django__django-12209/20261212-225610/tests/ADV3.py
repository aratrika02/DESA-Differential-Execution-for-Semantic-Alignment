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


class DeserSample(models.Model):
    id = models.UUIDField(primary_key=True, default=lambda: UUID(int=1))
    name = models.CharField(blank=True, max_length=100)

    class Meta:
        app_label = 'contenttypes'


with connection.schema_editor() as editor:
    editor.create_model(DeserSample)

key = UUID(int=2)
key2 = UUID(int=3)


def deser_save():
    data = json.dumps([{'model': 'contenttypes.desersample', 'pk': str(key), 'fields': {'name': 'from fixture'}}])
    for d in serializers.deserialize('json', data):
        d.save()


def raw_save():
    obj = DeserSample(id=key2, name='raw')
    models.Model.save_base(obj, raw=True)


case('create_a', lambda: DeserSample.objects.create(id=key, name='orig'))
case('deserialize_save', deser_save)
case('deserialize_names', lambda: list(DeserSample.objects.filter(pk=key).values_list('name', flat=True)))

case('create_b', lambda: DeserSample.objects.create(id=key2, name='orig'))
case('raw_save_base', raw_save)
case('raw_names', lambda: list(DeserSample.objects.filter(pk=key2).values_list('name', flat=True)))
