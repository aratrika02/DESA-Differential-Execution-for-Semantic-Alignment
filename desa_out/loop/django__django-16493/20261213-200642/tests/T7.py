from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    MEDIA_ROOT='/tmp/media',
    USE_TZ=True,
)
django.setup()

from django.core.files.storage import FileSystemStorage, default_storage
from django.db import models


def describe_default(field):
    return {'uses_default': field.storage is default_storage,
            'has_storage_kwarg': 'storage' in field.deconstruct()[3]}


def check_custom_instance():
    storage = FileSystemStorage(location='/media/other')
    field = models.FileField(storage=storage)
    _, _, args, kwargs = field.deconstruct()
    return models.FileField(*args, **kwargs).storage.location == storage.location


case('implicit_default', lambda: describe_default(models.FileField()))
case('none_default', lambda: describe_default(models.FileField(storage=None)))
case('explicit_default_instance', lambda: describe_default(models.FileField(storage=default_storage)))
case('custom_instance_location_retained', lambda: check_custom_instance())
