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
from django.db.models import prefetch_related_objects
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType


class Foo(models.Model):
    id = models.UUIDField(primary_key=True)
    name = models.CharField(max_length=50)

    class Meta:
        app_label = 'repro_app'


class Bar(models.Model):
    ct = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    obj_id = models.CharField(max_length=255)
    foo = GenericForeignKey('ct', 'obj_id')

    class Meta:
        app_label = 'repro_app'


with connection.schema_editor() as editor:
    for model in (ContentType, Foo, Bar):
        editor.create_model(model)

F1 = Foo.objects.create(id=uuid.UUID(int=1), name='f1')
F2 = Foo.objects.create(id=uuid.UUID(int=2), name='f2')


def cached_hit():
    bar = Bar.objects.create(foo=F1)
    bar.obj_id = str(F1.pk)
    before = len(connection.queries)
    target = bar.foo
    observe('cached_hit_queries', len(connection.queries) - before)
    return None if target is None else target.name


def direct_prefetch():
    Bar.objects.all().delete()
    Bar.objects.create(foo=F1)
    Bar.objects.create(foo=F2)
    rows = list(Bar.objects.order_by('pk'))
    prefetch_related_objects(rows, 'foo')
    return [None if r.foo is None else r.foo.name for r in rows]


case('cached_hit_name', cached_hit)
case('direct_prefetch_names', direct_prefetch)
