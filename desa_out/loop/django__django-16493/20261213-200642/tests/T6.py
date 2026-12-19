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

from django.core.files.storage import FileSystemStorage
from django.db import models


def check_custom_storage():
    storage = FileSystemStorage(location='/media/other')
    calls = []

    def get_storage():
        calls.append(1)
        return storage

    field = models.FileField(storage=get_storage)
    observe('calls_during_construction', len(calls))
    observe('custom_storage_is_callable_result', field.storage is storage)
    return field.deconstruct()[3].get('storage') is get_storage


case('custom_storage_callable_retained', lambda: check_custom_storage())
