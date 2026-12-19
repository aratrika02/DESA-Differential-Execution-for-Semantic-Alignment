from desa_obs import case, observe
import os
import stat
import sys
import tempfile
from io import BytesIO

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
        from django.core.files.uploadedfile import InMemoryUploadedFile

        previous = os.umask(0o077)
        try:
            with InMemoryUploadedFile(BytesIO(b'x'), None, 'small.txt', 'text/plain', 1, None) as upload:
                name = default_storage.save(upload.name, upload)
                observe('saved_mode', stat.S_IMODE(os.stat(default_storage.path(name)).st_mode))
        finally:
            os.umask(previous)


case('save_under_restrictive_umask', lambda: run())
