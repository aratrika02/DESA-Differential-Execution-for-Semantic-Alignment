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
        name = 'x.png'
        content = b'\x89PNG\r\n\x1a\nfake'
        (src / name).write_bytes(content)
        settings.configure(DEBUG=False, INSTALLED_APPS=['django.contrib.staticfiles'],
                           STATIC_URL='/static/', STATIC_ROOT=str(root), STATICFILES_DIRS=[str(src)],
                           DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
        django.setup()
        from django.core.files.storage import FileSystemStorage
        from django.contrib.staticfiles.storage import ManifestStaticFilesStorage
        source = FileSystemStorage(location=str(src))
        rows = list(ManifestStaticFilesStorage().post_process({name: (source, name)}))
        if len(rows) != 1 or not isinstance(rows[0], tuple) or len(rows[0]) != 3:
            observe('image_report_is_valid', False)
            return
        original, output, processed = rows[0]
        observe('image_report_is_valid', original == name and isinstance(output, str) and output != name and processed is True)
        observe('reported_copy_matches_source', (root / output).read_bytes() == content)

case('post_process_fresh_image', lambda: run())