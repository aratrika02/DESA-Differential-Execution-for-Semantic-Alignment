from desa_obs import case, observe
from pathlib import Path
from tempfile import TemporaryDirectory
import django
from django.conf import settings

def run():
    with TemporaryDirectory() as tmp:
        src, root = Path(tmp) / 'static_src', Path(tmp) / 'static_root'
        root.mkdir()
        files = [
            ('css/base.css', b'@import url("other.css");\nbody { background: url("../img/x.png"); }\n'),
            ('css/other.css', b'p { background: url("../img/x.png"); }\n'),
            ('css/dashboard.css', b'h1 { color: red; }\n'),
            ('img/x.png', b'\x89PNG\r\n\x1a\nfake'),
        ]
        for name, content in files:
            p = src / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(content)
        settings.configure(DEBUG=False, INSTALLED_APPS=['django.contrib.staticfiles'],
                           STATIC_URL='/static/', STATIC_ROOT=str(root), STATICFILES_DIRS=[str(src)],
                           DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
        django.setup()
        from django.core.files.storage import FileSystemStorage
        from django.contrib.staticfiles.storage import HashedFilesMixin, StaticFilesStorage

        class PlainHashedStorage(HashedFilesMixin, StaticFilesStorage):
            pass

        source = FileSystemStorage(location=str(src))
        storage = PlainHashedStorage(location=str(root))
        if not hasattr(storage, 'hashed_files'):
            storage.hashed_files = {}
        paths = {name: (source, name) for name, _ in files}
        rows = list(storage.post_process(paths))
        counts = {}
        for row in rows:
            counts[row[0]] = counts.get(row[0], 0) + 1
        observe('max_yields_per_file', max(counts.values()) if counts else 0)
        observe('dashboard_yields', counts.get('css/dashboard.css', 0))
        observe('reported_names', sorted(counts))

case('plain_hashed_storage_post_process', lambda: run())
