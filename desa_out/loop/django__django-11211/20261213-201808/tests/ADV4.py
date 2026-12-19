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
    name = models.CharField(max_length=50)

    class Meta:
        app_label = 'repro_app'


class Item(models.Model):
    foo = models.ForeignKey(Foo, on_delete=models.CASCADE, related_name='items')
    label = models.CharField(max_length=50)

    class Meta:
        app_label = 'repro_app'
        ordering = ['label']


class Bar(models.Model):
    ct = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    obj_id = models.CharField(max_length=255)
    foo = GenericForeignKey('ct', 'obj_id')

    class Meta:
        app_label = 'repro_app'


with connection.schema_editor() as editor:
    for model in (ContentType, Foo, Item, Bar):
        editor.create_model(model)

F = Foo.objects.create(id=uuid.UUID(int=1), name='f1')
Item.objects.create(foo=F, label='a')
Item.objects.create(foo=F, label='b')
Bar.objects.create(foo=F)


def plain_reverse():
    return [[i.label for i in f.items.all()] for f in Foo.objects.prefetch_related('items')]


def gfk_then_items():
    rows = list(Bar.objects.prefetch_related('foo__items'))
    return [[i.label for i in r.foo.items.all()] if r.foo is not None else None for r in rows]


case('plain_reverse_items', plain_reverse)
case('gfk_then_items', gfk_then_items)
