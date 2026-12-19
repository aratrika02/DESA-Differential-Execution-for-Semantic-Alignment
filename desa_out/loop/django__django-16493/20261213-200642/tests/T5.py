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
from django.db.migrations.writer import MigrationWriter

selected_storage = default_storage


def get_storage():
    return selected_storage


def round_trip():
    global selected_storage
    source, imports = MigrationWriter.serialize(models.FileField(storage=get_storage))
    other_storage = FileSystemStorage(location='/media/other')
    selected_storage = other_storage
    namespace = {}
    for statement in sorted(imports):
        exec(statement, namespace)
    rebuilt = eval(source, namespace)
    return rebuilt.storage is other_storage


case('serialized_field_follows_selector', lambda: round_trip())
