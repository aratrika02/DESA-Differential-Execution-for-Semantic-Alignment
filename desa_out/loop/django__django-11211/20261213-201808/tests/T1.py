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
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=50)

    class Meta:
        app_label = 'repro_app'


class Bar(models.Model):
    foo_content_type = models.ForeignKey(ContentType, related_name='actor', on_delete=models.CASCADE)
    foo_object_id = models.CharField(max_length=255, db_index=True)
    foo = GenericForeignKey('foo_content_type', 'foo_object_id')

    class Meta:
        app_label = 'repro_app'


def run():
    with connection.schema_editor() as editor:
        for model in (ContentType, Foo, Bar):
            editor.create_model(model)
    foo = Foo.objects.create(id=uuid.UUID(int=1), name='foo-name')
    bar = Bar.objects.create(foo=foo)

    def describe(row):
        target = row.foo
        if target is None:
            return None
        return {'matches_created_foo': target == foo, 'name': target.name}

    observe('plain_target', describe(Bar.objects.get(pk=bar.pk)))
    return describe(Bar.objects.all().prefetch_related('foo')[0])


case('prefetched_target', lambda: run())
