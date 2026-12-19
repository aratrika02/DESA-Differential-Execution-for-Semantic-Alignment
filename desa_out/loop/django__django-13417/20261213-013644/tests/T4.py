from desa_obs import case, observe
import warnings
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=True,
)
django.setup()

from django.core.paginator import Paginator, UnorderedObjectListWarning
from django.db import models
from django.db.models import Count

class Foo(models.Model):
    uuid = models.AutoField(primary_key=True)
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'
        ordering = ['name']

def warns(qs):
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter('always', UnorderedObjectListWarning)
        Paginator(qs, 5)
    return any(issubclass(warning.category, UnorderedObjectListWarning) for warning in recorded)

case('warns_unordered', lambda: warns(Foo.objects.annotate(Count('pk'))))
