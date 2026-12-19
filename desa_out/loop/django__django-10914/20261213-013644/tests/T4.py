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
            MEDIA_ROOT=root, MEDIA_URL='/media/', USE_TZ=True, FILE_UPLOAD_TEMP_DIR=root,
        )
        django.setup()
        from django.core.files.storage import default_storage
        from django.core.files.uploadedfile import InMemoryUploadedFile, TemporaryUploadedFile
        from django.test import override_settings

        def saved_mode(upload):
            name = default_storage.save(upload.name, upload)
            return stat.S_IMODE(os.stat(default_storage.path(name)).st_mode)

        _ = default_storage.file_permissions_mode
        previous = os.umask(0o077)
        try:
            with override_settings(FILE_UPLOAD_PERMISSIONS=0o654):
                observe('overridden_mode', default_storage.file_permissions_mode)
                with InMemoryUploadedFile(BytesIO(b'x'), None, 'small.txt', 'text/plain', 1, None) as upload:
                    observe('memory_mode', saved_mode(upload))
                with TemporaryUploadedFile('large.txt', 'text/plain', 1, None) as upload:
                    upload.write(b'y')
                    upload.file.flush()
                    upload.seek(0)
                    observe('temporary_mode', saved_mode(upload))
        finally:
            os.umask(previous)


case('save_with_numeric_override', lambda: run())
