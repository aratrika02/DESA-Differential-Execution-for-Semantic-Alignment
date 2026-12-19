from desa_obs import case, observe
import os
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
            MEDIA_ROOT=root, MEDIA_URL='/media/', USE_TZ=True, FILE_UPLOAD_TEMP_DIR=root,
        )
        django.setup()
        from django.core.files.storage import default_storage
        from django.core.files.uploadedfile import TemporaryUploadedFile

        payload = b'uploaded bytes'
        with TemporaryUploadedFile('upload.txt', 'text/plain', len(payload), None) as upload:
            upload.write(payload)
            upload.file.flush()
            upload.seek(0)
            staging_path = upload.temporary_file_path()
            name = default_storage.save(upload.name, upload)
            observe('staging_path_exists', os.path.exists(staging_path))
            observe('upload_closed', upload.closed)
            with default_storage.open(name, 'rb') as saved:
                observe('payload_preserved', saved.read() == payload)


case('save_temporary_upload_without_closing', lambda: run())
