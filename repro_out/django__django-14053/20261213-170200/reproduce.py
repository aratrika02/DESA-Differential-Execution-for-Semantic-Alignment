import os
import shutil
import tempfile

import django
from django.conf import settings

tmpdir = tempfile.mkdtemp()
static_src = os.path.join(tmpdir, 'static_src')
static_root = os.path.join(tmpdir, 'static_root')
os.makedirs(os.path.join(static_src, 'css'))
os.makedirs(os.path.join(static_src, 'img'))
os.makedirs(static_root)

with open(os.path.join(static_src, 'css', 'base.css'), 'w') as f:
    f.write('@import url("other.css");\nbody { background: url("../img/x.png"); }\n')
with open(os.path.join(static_src, 'css', 'other.css'), 'w') as f:
    f.write('p { background: url("../img/x.png"); }\n')
with open(os.path.join(static_src, 'css', 'dashboard.css'), 'w') as f:
    f.write('h1 { color: red; }\n')
with open(os.path.join(static_src, 'img', 'x.png'), 'wb') as f:
    f.write(b'\x89PNG\r\n\x1a\nfake')

settings.configure(
    DEBUG=False,
    INSTALLED_APPS=['django.contrib.staticfiles'],
    STATIC_URL='/static/',
    STATIC_ROOT=static_root,
    STATICFILES_DIRS=[static_src],
    STATICFILES_FINDERS=['django.contrib.staticfiles.finders.FileSystemFinder'],
    STATICFILES_STORAGE='django.contrib.staticfiles.storage.ManifestStaticFilesStorage',
    DATABASES={},
    USE_TZ=True,
)
django.setup()

from django.contrib.staticfiles.management.commands.collectstatic import (  # noqa: E402
    Command as CollectstaticCommand,
)

collectstatic_args = {
    'interactive': False,
    'verbosity': 0,
    'link': False,
    'clear': False,
    'dry_run': False,
    'post_process': True,
    'use_default_ignore_patterns': True,
    'ignore_patterns': [],
}

cmd = CollectstaticCommand()
cmd.set_options(**collectstatic_args)
stats = cmd.collect()

post_processed = stats['post_processed']
print('post_processed list:')
for name in post_processed:
    print('  %r' % name)

duplicates = sorted({name for name in post_processed if post_processed.count(name) > 1})
print('duplicated entries: %r' % (duplicates,))

shutil.rmtree(tmpdir, ignore_errors=True)

if duplicates:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
