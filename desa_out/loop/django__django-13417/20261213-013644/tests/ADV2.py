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
from django.forms import modelformset_factory


class Foo(models.Model):
    uuid = models.AutoField(primary_key=True)
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'
        ordering = ['name']


FormSet = modelformset_factory(Foo, fields=['name'])


def order_by_of(qs):
    return list(FormSet(queryset=qs).get_queryset().query.order_by)


case('grouped_formset_order_by', lambda: order_by_of(Foo.objects.annotate(Count('pk'))))
case('plain_formset_order_by', lambda: order_by_of(Foo.objects.all()))
case('cleared_formset_order_by', lambda: order_by_of(Foo.objects.order_by()))
