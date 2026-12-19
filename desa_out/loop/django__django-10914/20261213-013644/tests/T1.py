from desa_obs import case, observe
import sys
import tempfile

sys.dont_write_bytecode = True
import django
from django.conf import settings


def run():
    with tempfile.TemporaryDirectory() as root:
        settings.configure(
            DEBUG=False,
            DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
            INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
            MEDIA_ROOT=root, MEDIA_URL='/media/', USE_TZ=True,
        )
        django.setup()
        from django.core.files.storage import default_storage

        observe('setting_mode', settings.FILE_UPLOAD_PERMISSIONS)
        observe('storage_mode', default_storage.file_permissions_mode)


case('default_permissions', lambda: run())
