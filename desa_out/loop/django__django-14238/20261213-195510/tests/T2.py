from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
django.setup()

from django.db import models
from django.test import override_settings

class MySmallAutoField(models.SmallAutoField):
    pass

def define_model():
    with override_settings(DEFAULT_AUTO_FIELD='__main__.MySmallAutoField'):
        class MyModel(models.Model):
            class Meta:
                app_label = 'testapp'

    pk = MyModel._meta.pk
    return {'configured_type': isinstance(pk, MySmallAutoField), 'primary_key': pk.primary_key}

case('small_default_pk', lambda: define_model())
