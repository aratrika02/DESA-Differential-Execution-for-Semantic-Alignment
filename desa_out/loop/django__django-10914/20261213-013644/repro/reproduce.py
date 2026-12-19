"""Reproduce: default FILE_UPLOAD_PERMISSIONS should be 0o644.

With the default settings, a file uploaded through the
TemporaryUploadedFile path (i.e. data larger than
FILE_UPLOAD_MAX_MEMORY_SIZE) is stored with the 0o600 permissions that
tempfile.NamedTemporaryFile() gives the temporary file, whereas a file
uploaded through the InMemoryUploadedFile path gets the umask-derived
0o644.  The issue asks for FILE_UPLOAD_PERMISSIONS to default to 0o644
so that all uploads are consistent.
"""
import os
import stat
import tempfile
from io import BytesIO

import django
from django.conf import settings

media_root = tempfile.mkdtemp(prefix='django_upload_perm_')

settings.configure(
    DEBUG=False,
    DATABASES={},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    MEDIA_ROOT=media_root,
    MEDIA_URL='/media/',
    USE_TZ=True,
)
django.setup()

from django.core.files.storage import default_storage  # noqa: E402
from django.core.files.uploadedfile import (  # noqa: E402
    InMemoryUploadedFile, TemporaryUploadedFile,
)

print('settings.FILE_UPLOAD_MAX_MEMORY_SIZE =', settings.FILE_UPLOAD_MAX_MEMORY_SIZE)
print('settings.FILE_UPLOAD_PERMISSIONS =', settings.FILE_UPLOAD_PERMISSIONS)
print('settings.FILE_UPLOAD_DIRECTORY_PERMISSIONS =', settings.FILE_UPLOAD_DIRECTORY_PERMISSIONS)
print('storage.file_permissions_mode =', default_storage.file_permissions_mode)

# Make the test independent of the umask of the shell that runs it.
os.umask(0o022)

# Small upload -> InMemoryUploadedFile.
in_memory = InMemoryUploadedFile(BytesIO(b'a' * 100), None, 'small.txt', 'text/plain', 100, None)
small_name = default_storage.save('small.txt', in_memory)
small_mode = stat.S_IMODE(os.stat(default_storage.path(small_name)).st_mode)

# Large upload -> TemporaryUploadedFile (tempfile.NamedTemporaryFile + os.rename).
temporary = TemporaryUploadedFile('large.txt', 'text/plain', 1000, None)
temporary.file.write(b'b' * 1000)
temporary.file.flush()
temporary.seek(0)
large_name = default_storage.save('large.txt', temporary)
large_mode = stat.S_IMODE(os.stat(default_storage.path(large_name)).st_mode)
temporary.close()

print('file saved from InMemoryUploadedFile: 0o%03o' % small_mode)
print('file saved from TemporaryUploadedFile: 0o%03o' % large_mode)

expected = 0o644
problems = []
if settings.FILE_UPLOAD_PERMISSIONS != expected:
    problems.append(
        'default FILE_UPLOAD_PERMISSIONS is %r, expected 0o644' % (settings.FILE_UPLOAD_PERMISSIONS,)
    )
if large_mode != expected:
    problems.append(
        'file saved from a TemporaryUploadedFile has permissions 0o%03o, expected 0o644' % large_mode
    )
if small_mode != large_mode:
    problems.append(
        'inconsistent permissions between upload handlers: 0o%03o vs 0o%03o'
        % (small_mode, large_mode)
    )

if problems:
    for problem in problems:
        print('PROBLEM:', problem)
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
