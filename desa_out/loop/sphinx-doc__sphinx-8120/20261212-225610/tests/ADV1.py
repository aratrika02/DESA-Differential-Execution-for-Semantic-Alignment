from desa_obs import case, observe
import tempfile
from pathlib import Path

from sphinx.application import Sphinx
from sphinx.locale import get_translation
from sphinx.util.i18n import CatalogInfo

HEADER = 'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'

def run():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        messages = src / 'locale' / 'da_DK' / 'LC_MESSAGES'
        messages.mkdir(parents=True)
        (src / 'conf.py').write_text("master_doc = 'index'\nlanguage = 'da_DK'\nlocale_dirs = ['locale']\ngettext_auto_build = True\n", encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n', encoding='utf-8')
        (messages / 'sphinx.po').write_text(HEADER + 'msgid "Fig. %s"\nmsgstr "Foobar %s"\n', encoding='utf-8')
        ext = root / 'ext' / 'da' / 'LC_MESSAGES'
        ext.mkdir(parents=True)
        (ext / 'myext.po').write_text(HEADER + 'msgid "Hello ext"\nmsgstr "Ext hello"\n', encoding='utf-8')
        CatalogInfo(str(ext), 'myext', 'utf-8').write_mo('da')
        app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'html', status=None, warning=None)
        translate = get_translation('sphinx')
        observe('figure_translation', translate('Fig. %s'))
        observe('listing_translation', translate('Listing %s'))
        app.add_message_catalog('myext', str(root / 'ext'))
        observe('ext_translation', get_translation('myext')('Hello ext'))

case('country_code_language_override', lambda: run())
