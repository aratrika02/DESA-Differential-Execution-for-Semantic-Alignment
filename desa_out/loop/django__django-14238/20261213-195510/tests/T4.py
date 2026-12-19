from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    DEFAULT_AUTO_FIELD='django.db.models.AutoField',
)
django.setup()

from django.contrib.contenttypes.apps import ContentTypesConfig
from django.db import models
from django.test import override_settings

class MySmallAutoField(models.SmallAutoField):
    pass

class CustomDefaultConfig(ContentTypesConfig):
    default_auto_field = '__main__.MySmallAutoField'

def define_model():
    with override_settings(INSTALLED_APPS=['__main__.CustomDefaultConfig']):
        class AppModel(models.Model):
            class Meta:
                app_label = 'contenttypes'

        pk = AppModel._meta.pk
        return isinstance(pk, MySmallAutoField) and pk.primary_key

case('app_default_pk', lambda: define_model())
