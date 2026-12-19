from desa_obs import case, observe
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import django
from django.conf import settings

def run():
    with TemporaryDirectory() as tmp:
        src, root = Path(tmp) / 'static_src', Path(tmp) / 'static_root'
        root.mkdir()
        for name, content in [
            ('css/nested/base.css', b'@import url("../other.css");\n'),
            ('css/other.css', b'p { background: url("../img/x.png"); }\n'),
            ('css/dashboard.css', b'h1 { color: red; }\n'),
            ('img/x.png', b'\x89PNG\r\n\x1a\nfake'),
        ]:
            path = src / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            os.utime(str(path), (946684800, 946684800))
        settings.configure(DEBUG=False, INSTALLED_APPS=['django.contrib.staticfiles'],
                           STATIC_URL='/static/', STATIC_ROOT=str(root), STATICFILES_DIRS=[str(src)],
                           STATICFILES_FINDERS=['django.contrib.staticfiles.finders.FileSystemFinder'],
                           STATICFILES_STORAGE='django.contrib.staticfiles.storage.ManifestStaticFilesStorage',
                           DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
        django.setup()
        from django.contrib.staticfiles.management.commands.collectstatic import Command
        def collect():
            cmd = Command()
            cmd.set_options(interactive=False, verbosity=0, link=False, clear=False,
                            dry_run=False, post_process=True, use_default_ignore_patterns=True, ignore_patterns=[])
            return cmd.collect()
        collect()
        second = collect()
        observe('second_processed', sorted(second['post_processed']))
        observe('second_unmodified', sorted(second['unmodified']))

case('collectstatic_unchanged_rerun', lambda: run())