from desa_obs import case, observe
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import django
from django.conf import settings

def run():
    with TemporaryDirectory() as tmp:
        src, root = Path(tmp) / 'static_src', Path(tmp) / 'static_root'
        src.mkdir()
        root.mkdir()
        (src / 'a.css').write_bytes(b'@import url("b.css");\n')
        (src / 'b.css').write_bytes(b'@import url("a.css");\n')
        settings.configure(DEBUG=False, INSTALLED_APPS=['django.contrib.staticfiles'],
                           STATIC_URL='/static/', STATIC_ROOT=str(root), STATICFILES_DIRS=[str(src)],
                           STATICFILES_FINDERS=['django.contrib.staticfiles.finders.FileSystemFinder'],
                           STATICFILES_STORAGE='django.contrib.staticfiles.storage.ManifestStaticFilesStorage',
                           DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
        django.setup()
        from django.core.management import call_command
        err = StringIO()
        try:
            call_command('collectstatic', interactive=False, verbosity=0, stderr=err)
        except RuntimeError as exc:
            observe('error_message', str(exc))
            raise
        finally:
            observe('stderr', err.getvalue())

case('collect_import_loop', lambda: run())