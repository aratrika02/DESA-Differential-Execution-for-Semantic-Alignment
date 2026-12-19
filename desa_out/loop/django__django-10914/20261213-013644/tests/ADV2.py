from desa_obs import case, observe
import os
import stat
import sys
import tempfile
from unittest import mock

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
        from django.db.models import FileField
        from django.db.models.fields.files import FieldFile

        field = FileField(upload_to='docs')
        field.name = 'myfile'
        field.attname = 'myfile'

        class Inst:
            pass

        def mode_of(name):
            return stat.S_IMODE(os.stat(default_storage.path(name)).st_mode)

        def make(fname, payload):
            up = TemporaryUploadedFile(fname, 'text/plain', len(payload), None)
            up.write(payload)
            up.file.flush()
            up.seek(0)
            return up

        previous = os.umask(0o022)
        try:
            payload = b'q' * 300
            up = make('large.txt', payload)
            ff = FieldFile(Inst(), field, None)
            ff.save('large.txt', up, save=False)
            observe('saved_name', ff.name)
            observe('mode_rename', mode_of(ff.name))
            try:
                up.close()
            except Exception:
                pass

            up2 = make('large2.txt', payload)
            staging = up2.temporary_file_path()
            ff2 = FieldFile(Inst(), field, None)
            with mock.patch('django.core.files.move.os.rename', side_effect=OSError()):
                ff2.save('large2.txt', up2, save=False)
            observe('mode_fallback', mode_of(ff2.name))
            with default_storage.open(ff2.name, 'rb') as f:
                observe('fallback_content_ok', f.read() == payload)
            observe('fallback_staging_removed', not os.path.exists(staging))
            try:
                up2.close()
            except Exception:
                pass
        finally:
            os.umask(previous)


case('fieldfile_save_temporary_upload', lambda: run())
