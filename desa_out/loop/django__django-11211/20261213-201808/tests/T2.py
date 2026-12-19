from desa_obs import case, observe
import os
import sys
import types
import uuid

import django
from django.conf import settings

app = types.ModuleType('repro_app')
app.__path__ = [os.path.dirname(os.path.abspath(__file__))]
sys.modules['repro_app'] = app
settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'repro_app'],
    USE_TZ=True,
)
django.setup()

from django.db import connection, models
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType


class Foo(models.Model):
    id = models.UUIDField(primary_key=True)

    class Meta:
        app_label = 'repro_app'


class Bar(models.Model):
    foo_content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    foo_object_id = models.CharField(max_length=255)
    foo = GenericForeignKey('foo_content_type', 'foo_object_id')

    class Meta:
        app_label = 'repro_app'


def reference(row):
    return (row.foo_content_type_id, row.foo_object_id)


def run():
    with connection.schema_editor() as editor:
        for model in (ContentType, Foo, Bar):
            editor.create_model(model)
    foo = Foo.objects.create(id=uuid.UUID('12345678-1234-5678-1234-567812345678'))
    bar = Bar.objects.create(foo=foo)
    before = reference(Bar.objects.get(pk=bar.pk))
    loaded = Bar.objects.prefetch_related('foo').get(pk=bar.pk)
    observe('content_type_retained', loaded.foo_content_type_id == before[0])
    object_id = loaded.foo_object_id
    observe('loaded_object_uuid', None if object_id is None else str(uuid.UUID(str(object_id))))
    observe('database_reference_unchanged', reference(Bar.objects.get(pk=bar.pk)) == before)


case('prefetch_reference_fields', lambda: run())
