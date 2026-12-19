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
            ('css/base.css', b'@import url("other.css");\n'),
            ('css/other.css', b'p { background: url("../img/x.png"); }\n'),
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
        list(ManifestStaticFilesStorage().post_process(paths))
        reloaded = ManifestStaticFilesStorage()
        base, other, image = [reloaded.url(name)[len(settings.STATIC_URL):] for name, _ in files]
        observe('reloaded_paths_are_hashed', all(path != name for path, (name, _) in zip((base, other, image), files)))
        base_text = (root / base).read_text(encoding='utf-8')
        other_text = (root / other).read_text(encoding='utf-8')
        observe('references_match_final_paths', Path(other).name in base_text and '../' + image in other_text and (root / image).is_file())
        observe('extra_hashed_base_copies', sorted(p.name for p in (root / 'css').glob('base.*.css') if p != root / base))

case('reload_processed_assets', lambda: run())