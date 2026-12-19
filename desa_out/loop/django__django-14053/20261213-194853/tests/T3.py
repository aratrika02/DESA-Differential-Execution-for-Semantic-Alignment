from desa_obs import case, observe
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import django
from django.conf import settings

def run():
    with TemporaryDirectory() as tmp:
        src, root = Path(tmp) / 'static_src', Path(tmp) / 'static_root'
        root.mkdir()
        # The extra directory level puts base.css first on the buggy pass,
        # irrespective of the filesystem's listing order.
        for name, content in [
            ('css/nested/base.css', b'@import url("../other.css");\n'),
            ('css/other.css', b'p { background: url("../img/x.png"); }\n'),
            ('css/dashboard.css', b'h1 { color: red; }\n'),
            ('img/x.png', b'\x89PNG\r\n\x1a\nfake'),
        ]:
            path = src / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        settings.configure(DEBUG=False, INSTALLED_APPS=['django.contrib.staticfiles'],
                           STATIC_URL='/static/', STATIC_ROOT=str(root), STATICFILES_DIRS=[str(src)],
                           STATICFILES_FINDERS=['django.contrib.staticfiles.finders.FileSystemFinder'],
                           STATICFILES_STORAGE='django.contrib.staticfiles.storage.ManifestStaticFilesStorage',
                           DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
        django.setup()
        from django.core.management import call_command
        stdout = StringIO()
        call_command('collectstatic', interactive=False, verbosity=2, stdout=stdout)
        lines = stdout.getvalue().splitlines()
        summary = next((line for line in lines if 'static files copied' in line), '')
        count = re.search(r'(\d+) post-processed', summary)
        observe('summary_post_processed', int(count.group(1)) if count else None)
        observe('base_log_count', sum(line.startswith("Post-processed 'css/nested/base.css' as ") for line in lines))

case('collectstatic_first_run', lambda: run())