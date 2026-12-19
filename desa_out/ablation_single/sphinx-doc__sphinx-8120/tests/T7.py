from desa_obs import case, observe
import tempfile
from pathlib import Path

from sphinx import locale
from sphinx.application import Sphinx
from sphinx.util.i18n import CatalogInfo


def read_extension_messages():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        src.mkdir()
        locales = root / 'extension_locale'
        messages = locales / 'da' / 'LC_MESSAGES'
        messages.mkdir(parents=True)
        domain = 'test_extension_catalog'
        (messages / (domain + '.po')).write_text('''msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"

msgid "Original extension message"
msgstr "Translated extension message"
''', encoding='utf-8')
        CatalogInfo(str(messages), domain, 'utf-8').write_mo('da')
        (src / 'conf.py').write_text("master_doc = 'index'\nlanguage = 'da'\n", encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'html', status=None, warning=None)
        app.add_message_catalog(domain, str(locales))
        translate = locale.get_translation(domain)
        return [translate('Original extension message'), translate('Not in the extension catalog')]


case('extension_messages', lambda: read_extension_messages())