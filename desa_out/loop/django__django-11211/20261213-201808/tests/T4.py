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


class Bar(models.Model):
    foo_content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    foo_object_id = models.CharField(max_length=255)
    foo = GenericForeignKey('foo_content_type', 'foo_object_id')

    class Meta:
        app_label = 'repro_app'


def run():
    with connection.schema_editor() as editor:
        for model in (ContentType, Foo, Bar):
            editor.create_model(model)
    first = Foo.objects.create(id=uuid.UUID(int=1), name='first')
    second = Foo.objects.create(id=uuid.UUID(int=2), name='second')
    for target in (second, first, second):
        Bar.objects.create(foo=target)

    start = len(connection.queries)
    rows = list(Bar.objects.order_by('pk').prefetch_related('foo'))
    evaluated = connection.queries
    observe('foo_queries_during_evaluation', sum('repro_app_foo' in entry['sql'].lower() for entry in evaluated[start:]))
    targets = [row.foo for row in rows]
    observe('queries_on_relation_access', len(connection.queries) - len(evaluated))
    return [None if target is None else target.name for target in targets]


case('target_names_in_bar_order', lambda: run())
