from desa_obs import case, observe
import tempfile
from pathlib import Path

from sphinx.application import Sphinx


def read_formats():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        messages = src / 'locale' / 'da' / 'LC_MESSAGES'
        messages.mkdir(parents=True)
        (messages / 'sphinx.po').write_text('''msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"

msgid "Fig. %s"
msgstr "Foobar %s"
''', encoding='utf-8')
        (src / 'conf.py').write_text("master_doc = 'index'\nlanguage = 'da'\nlocale_dirs = ['locale']\ngettext_auto_build = True\nnumfig = True\n", encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'html', status=None, warning=None)
        observe('listing_format', app.config.numfig_format['code-block'])
        return app.config.numfig_format['figure']


case('figure_format', lambda: read_formats())