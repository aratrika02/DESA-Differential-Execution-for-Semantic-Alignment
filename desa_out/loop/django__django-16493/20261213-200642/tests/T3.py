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

from django.core.files.storage import default_storage
from django.db import models


def get_storage():
    return default_storage


def check_clone():
    clone = models.FileField(storage=get_storage).clone()
    return clone.deconstruct()[3].get('storage') is get_storage


case('clone_retains_callable', lambda: check_clone())
