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

class Bar(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'

case('plain_ordered', lambda: Bar.objects.all().ordered)
case('grouped_ordered', lambda: Bar.objects.annotate(Count('pk')).ordered)
