from desa_obs import case, observe
from pathlib import Path
from tempfile import TemporaryDirectory
import django
from django.conf import settings

def run():
    with TemporaryDirectory() as tmp:
        src, root = Path(tmp) / 'static_src', Path(tmp) / 'static_root'
        src.mkdir()
        root.mkdir()
        name = 'dashboard.css'
        (src / name).write_bytes(b'h1 { color: red; }\n')
        settings.configure(DEBUG=False, INSTALLED_APPS=['django.contrib.staticfiles'],
                           STATIC_URL='/static/', STATIC_ROOT=str(root), STATICFILES_DIRS=[str(src)],
                           DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
        django.setup()
        from django.core.files.storage import FileSystemStorage
        from django.contrib.staticfiles.storage import ManifestStaticFilesStorage
        source = FileSystemStorage(location=str(src))
        rows = list(ManifestStaticFilesStorage().post_process({name: (source, name)}, dry_run=True))
        observe('dry_run_report_count', len(rows))
        observe('dry_run_output_entries', sorted(p.name for p in root.iterdir()))

case('post_process_dry_run', lambda: run())