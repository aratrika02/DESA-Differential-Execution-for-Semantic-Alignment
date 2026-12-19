from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    DEFAULT_AUTO_FIELD='django.db.models.AutoField',
)
django.setup()

from django.db import models

class MyBigAutoField(models.BigAutoField):
    pass

def define_model():
    class ExplicitModel(models.Model):
        key = MyBigAutoField(primary_key=True)

        class Meta:
            app_label = 'testapp'

    opts = ExplicitModel._meta
    return {
        'uses_explicit_key': opts.pk is opts.get_field('key') and isinstance(opts.pk, MyBigAutoField),
        'has_id_field': any(field.name == 'id' for field in opts.get_fields()),
    }

case('explicit_pk', lambda: define_model())
