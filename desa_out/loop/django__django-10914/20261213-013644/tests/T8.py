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
        settings.configure(
            DEBUG=False,
            DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
            INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
            MEDIA_ROOT=root, MEDIA_URL='/media/', USE_TZ=True,
        )
        django.setup()
        from django.core.files.base import ContentFile
        from django.core.files.storage import default_storage

        observe('directory_setting', settings.FILE_UPLOAD_DIRECTORY_PERMISSIONS)
        previous = os.umask(0o027)
        try:
            name = default_storage.save('new-dir/upload.txt', ContentFile(b'x'))
            parent = os.path.dirname(default_storage.path(name))
            observe('parent_mode', stat.S_IMODE(os.stat(parent).st_mode))
        finally:
            os.umask(previous)


case('save_into_new_upload_directory', lambda: run())
