from desa_obs import case, observe
import re
import tempfile
from pathlib import Path

from sphinx.application import Sphinx
from sphinx.util.i18n import CatalogInfo


def render():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        header = 'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
        for directory, ordinal in [('first', 'First'), ('second', 'Second')]:
            messages = src / directory / 'da' / 'LC_MESSAGES'
            messages.mkdir(parents=True)
            entry = 'msgid "{0} original paragraph."\nmsgstr "{0} translated paragraph."\n'.format(ordinal)
            po = messages / 'index.po'
            po.write_text(header + entry, encoding='utf-8')
            CatalogInfo(str(messages), 'index', 'utf-8').write_mo('da')
            po.unlink()
        (src / 'conf.py').write_text("master_doc = 'index'\nlanguage = 'da'\nlocale_dirs = ['first', 'second']\ngettext_auto_build = False\n", encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n\nFirst original paragraph.\n\nSecond original paragraph.\n', encoding='utf-8')
        out = root / 'out'
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'html', status=None, warning=None)
        app.build()
        html = (out / 'index.html').read_text(encoding='utf-8')
        return re.findall(r'<p>([^<]*)</p>', html)


case('rendered_paragraphs', lambda: render())