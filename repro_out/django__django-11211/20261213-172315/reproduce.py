import os
import sys
import types
import uuid

import django
from django.conf import settings

# Build a tiny app module in memory so we can define models without touching the repo.
app = types.ModuleType('repro_app')
app.__path__ = [os.path.dirname(os.path.abspath(__file__))]
sys.modules['repro_app'] = app

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=[
        'django.contrib.contenttypes',
        'repro_app',
    ],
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
    foo_content_type = models.ForeignKey(
        ContentType, related_name='actor', on_delete=models.CASCADE, db_index=True
    )
    foo_object_id = models.CharField(max_length=255, db_index=True)
    foo = GenericForeignKey('foo_content_type', 'foo_object_id')

    class Meta:
        app_label = 'repro_app'


with connection.schema_editor() as editor:
    editor.create_model(ContentType)
    editor.create_model(Foo)
    editor.create_model(Bar)

foo = Foo.objects.create(name='foo-name')
bar = Bar.objects.create(foo=foo)

# Sanity check: non-prefetched access works.
fresh = Bar.objects.get(pk=bar.pk)
print('non-prefetched bar.foo name:', fresh.foo.name if fresh.foo is not None else None)

prefetched = Bar.objects.all().prefetch_related('foo')[0]
print('prefetched bar.foo:', prefetched.foo)
print('prefetched bar.foo name:', prefetched.foo.name if prefetched.foo is not None else None)

if prefetched.foo is None:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
