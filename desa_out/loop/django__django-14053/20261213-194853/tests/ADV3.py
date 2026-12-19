from desa_obs import case, observe
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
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
        stdout = StringIO()
        with mock.patch('builtins.input', return_value='yes') as fake_input:
            call_command('collectstatic', interactive=True, verbosity=2, stdout=stdout)
        observe('prompt_calls', fake_input.call_count)
        lines = stdout.getvalue().splitlines()
        summary = next((l for l in lines if 'static files copied' in l), '')
        m = re.search(r'(\d+) post-processed', summary)
        observe('summary_post_processed', int(m.group(1)) if m else None)
        c = re.search(r'(\d+) static files copied', summary)
        observe('copied_count', int(c.group(1)) if c else None)
        observe('dashboard_log_count', sum(l.startswith("Post-processed 'css/dashboard.css' as ") for l in lines))

case('collectstatic_interactive', lambda: run())
