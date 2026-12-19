from desa_obs import case, observe
from collections import OrderedDict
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
            path = src / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        settings.configure(DEBUG=False, INSTALLED_APPS=['django.contrib.staticfiles'],
                           STATIC_URL='/static/', STATIC_ROOT=str(root), STATICFILES_DIRS=[str(src)],
                           DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
        django.setup()
        from django.core.files.storage import FileSystemStorage
        from django.contrib.staticfiles.storage import ManifestStaticFilesStorage
        source = FileSystemStorage(location=str(src))
        paths = OrderedDict((name, (source, name)) for name, _ in files)
        rows = list(ManifestStaticFilesStorage().post_process(paths))
        base_paths = [path for original, path, _ in rows if original == 'css/base.css']
        final_url = ManifestStaticFilesStorage().url('css/base.css')
        observe('base_reports', len(base_paths))
        observe('base_reports_with_nonfinal_path', sum(path != final_url[len(settings.STATIC_URL):] for path in base_paths))

case('post_process_nested_css', lambda: run())