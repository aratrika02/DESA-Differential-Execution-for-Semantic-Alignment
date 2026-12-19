from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    DEFAULT_AUTO_FIELD='django.db.models.SmallAutoField',
)
django.setup()

from django.db import models

def define_model():
    class MyModel(models.Model):
        class Meta:
            app_label = 'testapp'

    pk = MyModel._meta.pk
    return isinstance(pk, models.SmallAutoField) and pk.primary_key

case('builtin_small_default_pk', lambda: define_model())
