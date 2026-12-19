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


def restaurant_pk():
    class Place(models.Model):
        class Meta:
            app_label = 'reproapp_custom_link'

    class Restaurant(Place):
        base_place = models.OneToOneField(Place, on_delete=models.CASCADE, parent_link=True)

        class Meta:
            app_label = 'reproapp_custom_link'

    observe('implicit_field_present', any(f.name == 'place_ptr' for f in Restaurant._meta.get_fields()))
    return Restaurant(base_place_id=19).pk


case('restaurant_pk', lambda: restaurant_pk())
