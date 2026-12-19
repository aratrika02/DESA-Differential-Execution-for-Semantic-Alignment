from desa_obs import case, observe
import os
import stat
import sys
import tempfile

sys.dont_write_bytecode = True
import django
from django.conf import settings


def run():
    with tempfile.TemporaryDirectory() as root:
        staging = os.path.join(root, 'staging')
        os.mkdir(staging)
        settings.configure(
            DEBUG=False,
            DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
            INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
            MEDIA_ROOT=os.path.join(root, 'media'), MEDIA_URL='/media/', USE_TZ=True,
            FILE_UPLOAD_TEMP_DIR=staging,
        )
        django.setup()
        from django.core.files.uploadedfile import TemporaryUploadedFile

        previous = os.umask(0o022)
        try:
            with TemporaryUploadedFile('staged.txt', 'text/plain', 1, None) as upload:
                upload.write(b'x')
                upload.file.flush()
                observe('staged_mode', stat.S_IMODE(os.stat(upload.temporary_file_path()).st_mode))
        finally:
            os.umask(previous)


case('inspect_unsaved_temporary_upload', lambda: run())
