from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import models


def implicit_link_pk():
    class Place(models.Model):
        class Meta:
            app_label = 'reproapp_implicit_link'

    class Restaurant(Place):
        class Meta:
            app_label = 'reproapp_implicit_link'

    return Restaurant(place_ptr_id=31).pk


case('implicit_link_pk', lambda: implicit_link_pk())
