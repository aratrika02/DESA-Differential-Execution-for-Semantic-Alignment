from desa_obs import case, observe
import os
from pathlib import Path
import tempfile

os.environ['SOURCE_DATE_EPOCH'] = '0'
from sphinx.application import Sphinx


def build():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, out = root / 'src', root / 'out'
        templates = src / '_templates'
        templates.mkdir(parents=True)
        (src / 'conf.py').write_text("master_doc = 'index'\ntemplates_path = ['_templates']\n", encoding='utf-8')
        (src / 'index.rst').write_text('Index\n=====\n', encoding='utf-8')
        (templates / 'example.html').write_text("{{ _('Type') }} {{ _('Type') }}\n", encoding='utf-8')
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'gettext',
                     status=None, warning=None, freshenv=True)
        app.build()
        pot = (out / 'sphinx.pot').read_text(encoding='utf-8')
        refs = []
        for block in pot.split('\n\n'):
            lines = block.splitlines()
            if 'msgid "Type"' in lines:
                for line in lines:
                    if line.startswith('#:'):
                        for ref in line[2:].split():
                            path, lineno = ref.rsplit(':', 1)
                            refs.append(Path(os.path.relpath(out / path, src)).as_posix() + ':' + lineno)
        return sorted(refs)


case('template_references', lambda: build())