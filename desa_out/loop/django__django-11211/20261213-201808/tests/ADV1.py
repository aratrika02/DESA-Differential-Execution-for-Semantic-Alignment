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
from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.contrib.contenttypes.models import ContentType


class Bar(models.Model):
    foo_content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    foo_object_id = models.CharField(max_length=255)
    foo = GenericForeignKey('foo_content_type', 'foo_object_id')

    class Meta:
        app_label = 'repro_app'


class Foo(models.Model):
    id = models.UUIDField(primary_key=True)
    name = models.CharField(max_length=50)
    bars = GenericRelation(Bar, content_type_field='foo_content_type', object_id_field='foo_object_id')

    class Meta:
        app_label = 'repro_app'


def setup():
    with connection.schema_editor() as editor:
        for model in (ContentType, Foo, Bar):
            editor.create_model(model)
    a = Foo.objects.create(id=uuid.UUID(int=1), name='first')
    b = Foo.objects.create(id=uuid.UUID(int=2), name='second')
    Bar.objects.create(foo=a)
    Bar.objects.create(foo=b)


def run():
    setup()
    foos = list(Foo.objects.order_by('name').prefetch_related('bars__foo'))
    observe('bars_per_foo', [len(f.bars.all()) for f in foos])
    return [[(bar.foo.name if bar.foo is not None else None) for bar in f.bars.all()] for f in foos]


case('nested_foo_names', lambda: run())
