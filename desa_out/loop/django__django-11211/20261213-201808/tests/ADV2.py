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


class Baz(models.Model):
    id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=50)

    class Meta:
        app_label = 'repro_app'


class Bar(models.Model):
    ct = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    obj_id = models.CharField(max_length=255)
    target = GenericForeignKey('ct', 'obj_id')

    class Meta:
        app_label = 'repro_app'


def run():
    with connection.schema_editor() as editor:
        for model in (ContentType, Foo, Baz, Bar):
            editor.create_model(model)
    f1 = Foo.objects.create(id=uuid.UUID(int=1), name='f1')
    f2 = Foo.objects.create(id=uuid.UUID(int=2), name='f2')
    z = Baz.objects.create(id=5, name='z5')
    Bar.objects.create(target=f1)
    Bar.objects.create(target=z)
    Bar.objects.create(target=f2)
    rows = list(Bar.objects.order_by('pk').prefetch_related('target'))
    names = [None if r.target is None else r.target.name for r in rows]
    observe('int_target_name', names[1])
    return names


case('mixed_target_names', lambda: run())
