from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    DEFAULT_AUTO_FIELD='__main__.MyBigAutoField',
)
django.setup()

from django.db import models

class MyBigAutoField(models.BigAutoField):
    pass

def define_model():
    class MyModel(models.Model):
        class Meta:
            app_label = 'testapp'

    pk = MyModel._meta.pk
    return {'configured_type': isinstance(pk, MyBigAutoField), 'primary_key': pk.primary_key}

case('big_default_pk', lambda: define_model())
