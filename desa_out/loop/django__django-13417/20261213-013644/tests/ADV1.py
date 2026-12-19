from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=True,
)
django.setup()

from django.db import connection, models
from django.db.models import Count


class Foo(models.Model):
    uuid = models.AutoField(primary_key=True)
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'
        ordering = ['name']


with connection.schema_editor() as editor:
    editor.create_model(Foo)

Foo.objects.create(uuid=1, name='b')
Foo.objects.create(uuid=2, name='a')

case('grouped_last_pk', lambda: Foo.objects.annotate(Count('pk')).last().pk)
case('plain_last_pk', lambda: Foo.objects.all().last().pk)
