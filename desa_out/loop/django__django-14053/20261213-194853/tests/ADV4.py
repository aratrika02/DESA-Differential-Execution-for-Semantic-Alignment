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
        for name, content in [
            ('css/base.css', b'@import url("other.css");\nbody { background: url("../img/x.png"); }\n'),
            ('css/other.css', b'p { background: url("../img/x.png"); }\n'),
            ('css/dashboard.css', b'h1 { color: red; }\n'),
            ('img/x.png', b'\x89PNG\r\n\x1a\nfake'),
        ]:
            p = src / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(content)
        settings.configure(DEBUG=False, INSTALLED_APPS=['django.contrib.staticfiles'],
                           STATIC_URL='/static/', STATIC_ROOT=str(root), STATICFILES_DIRS=[str(src)],
                           STATICFILES_FINDERS=['django.contrib.staticfiles.finders.FileSystemFinder'],
                           STATICFILES_STORAGE='django.contrib.staticfiles.storage.ManifestStaticFilesStorage',
                           DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
        django.setup()
        from django.core.management import call_command
        call_command('collectstatic', interactive=False, verbosity=0, stdout=StringIO())
        stdout = StringIO()
        call_command('collectstatic', interactive=False, verbosity=2, link=True, clear=True, stdout=stdout)
        lines = stdout.getvalue().splitlines()
        summary = next((l for l in lines if 'static files' in l and 'post-processed' in l), '')
        m = re.search(r'(\d+) post-processed', summary)
        observe('summary_post_processed', int(m.group(1)) if m else None)
        observe('summary_has_symlinked', 'symlinked' in summary)
        observe('dashboard_log_count', sum(l.startswith("Post-processed 'css/dashboard.css' as ") for l in lines))

case('collectstatic_link_clear', lambda: run())
