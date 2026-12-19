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

def define_model():
    with override_settings(DEFAULT_AUTO_FIELD='django.db.models.TextField'):
        try:
            class MyModel(models.Model):
                class Meta:
                    app_label = 'testapp'
        except ValueError as exc:
            observe('text_field_error', str(exc))
            raise

case('text_field_default', lambda: define_model())
