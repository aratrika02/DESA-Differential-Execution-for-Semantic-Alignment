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
            MEDIA_ROOT=root, MEDIA_URL='/media/', USE_TZ=True, FILE_UPLOAD_TEMP_DIR=root,
        )
        django.setup()
        from django.core.files.storage import default_storage
        from django.core.files.uploadhandler import (
            MemoryFileUploadHandler, TemporaryFileUploadHandler, StopFutureHandlers,
        )

        def mode_of(name):
            return stat.S_IMODE(os.stat(default_storage.path(name)).st_mode)

        previous = os.umask(0o022)
        try:
            payload = b'z' * 500
            # Large upload: temporary handler.
            th = TemporaryFileUploadHandler()
            th.new_file('f', 'large.txt', 'text/plain', len(payload), None)
            th.receive_data_chunk(payload, 0)
            tmp_upload = th.file_complete(len(payload))
            staging = tmp_upload.temporary_file_path()
            tname = default_storage.save('large.txt', tmp_upload)
            tmode = mode_of(tname)
            observe('handler_temp_mode', tmode)
            with default_storage.open(tname, 'rb') as f:
                observe('temp_content_ok', f.read() == payload)
            observe('temp_staging_removed', not os.path.exists(staging))
            try:
                tmp_upload.close()
            except Exception:
                pass

            # Small upload: memory handler.
            mh = MemoryFileUploadHandler()
            mh.handle_raw_input(None, {}, 100, b'', None)
            try:
                mh.new_file('f', 'small.txt', 'text/plain', 100, None)
            except StopFutureHandlers:
                pass
            mh.receive_data_chunk(b'a' * 100, 0)
            mem_upload = mh.file_complete(100)
            mname = default_storage.save('small.txt', mem_upload)
            mmode = mode_of(mname)
            observe('handler_memory_mode', mmode)
            observe('modes_consistent', tmode == mmode)
        finally:
            os.umask(previous)


case('save_handler_built_uploads', lambda: run())
