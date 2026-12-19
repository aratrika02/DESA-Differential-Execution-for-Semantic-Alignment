"""Reproduce: Django still accepts SQLite < 3.9.0 (issue: drop support for SQLite < 3.9.0)."""
import os
from unittest import mock

import django
from django.conf import settings

settings.configure(
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        },
    },
    INSTALLED_APPS=[],
    USE_TZ=True,
)
django.setup()

from sqlite3 import dbapi2

from django.core.exceptions import ImproperlyConfigured
from django.db.backends.sqlite3.base import check_sqlite_version

print('Real SQLite version:', dbapi2.sqlite_version)

# The issue says support for SQLite < 3.9.0 should be dropped, so a 3.8.x
# SQLite must be rejected by check_sqlite_version().
for version_info, version_str in [((3, 8, 3), '3.8.3'), ((3, 8, 2), '3.8.2')]:
    raised = None
    with mock.patch.object(dbapi2, 'sqlite_version_info', version_info), \
            mock.patch.object(dbapi2, 'sqlite_version', version_str):
        try:
            check_sqlite_version()
        except ImproperlyConfigured as exc:
            raised = exc
    print('check_sqlite_version() with SQLite %s -> %r' % (
        version_str, str(raised) if raised is not None else 'no exception',
    ))

# Also show what the documentation currently claims.
repo_root = os.path.dirname(os.path.dirname(os.path.abspath(django.__file__)))
docs_path = os.path.join(repo_root, 'docs', 'ref', 'databases.txt')
try:
    with open(docs_path, encoding='utf-8') as f:
        for line in f:
            if 'Django supports SQLite' in line:
                print('docs/ref/databases.txt says: %s' % line.strip())
except OSError as exc:
    print('could not read docs: %s' % exc)

# Decide whether the reported problem is present: SQLite 3.8.3 is still
# accepted (no ImproperlyConfigured raised).
problem = False
with mock.patch.object(dbapi2, 'sqlite_version_info', (3, 8, 3)), \
        mock.patch.object(dbapi2, 'sqlite_version', '3.8.3'):
    try:
        check_sqlite_version()
    except ImproperlyConfigured as exc:
        print('SQLite 3.8.3 rejected with: %s' % exc)
    else:
        problem = True
        print('SQLite 3.8.3 is still accepted: check_sqlite_version() did not raise '
              'ImproperlyConfigured, although support for SQLite < 3.9.0 should be dropped.')

if problem:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
