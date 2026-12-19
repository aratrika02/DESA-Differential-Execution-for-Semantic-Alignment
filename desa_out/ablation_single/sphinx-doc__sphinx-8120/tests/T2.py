from desa_obs import case, observe
import tempfile
from pathlib import Path

from sphinx.application import Sphinx
from sphinx.util.i18n import CatalogInfo


def read_formats():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        messages = src / 'site_messages' / 'da' / 'LC_MESSAGES'
        messages.mkdir(parents=True)
        po = messages / 'sphinx.po'
        po.write_text('''msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"

msgid "Fig. %s"
msgstr "Foobar %s"

msgid "Listing %s"
msgstr "Whatever %s"
''', encoding='utf-8')
        CatalogInfo(str(messages), 'sphinx', 'utf-8').write_mo('da')
        po.unlink()
        (src / 'conf.py').write_text("master_doc = 'index'\nlanguage = 'da'\nlocale_dirs = ['site_messages']\ngettext_auto_build = False\nnumfig = True\n", encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'html', status=None, warning=None)
        return {key: app.config.numfig_format[key] for key in ('figure', 'code-block')}


case('caption_formats', lambda: read_formats())