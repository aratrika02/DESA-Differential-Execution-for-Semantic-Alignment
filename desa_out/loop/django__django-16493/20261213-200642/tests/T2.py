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


def check_choices():
    other_storage = FileSystemStorage(location='/media/other')

    def get_storage():
        return selected_storage

    retained = []
    for selected_storage in (other_storage, default_storage, other_storage, default_storage):
        field = models.FileField(storage=get_storage)
        retained.append(field.deconstruct()[3].get('storage') is get_storage)
    return retained


case('callable_retained_per_choice', lambda: check_choices())
