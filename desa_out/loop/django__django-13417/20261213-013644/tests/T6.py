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

from django.db import models
from django.db.models import Count

class Foo(models.Model):
    uuid = models.AutoField(primary_key=True)
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'
        ordering = ['name']

def inspect(qs):
    observe('explicit_ordered', qs.ordered)
    sql = ' '.join(str(qs.query).upper().split())
    observe('explicit_has_order_by', ' ORDER BY ' in sql)

case('explicit_grouped', lambda: inspect(Foo.objects.annotate(Count('pk')).order_by('name')))
case('extra_ordered', lambda: Foo.objects.annotate(Count('pk')).extra(order_by=['name']).ordered)
