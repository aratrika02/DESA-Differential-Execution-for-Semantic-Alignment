from desa_obs import case, observe
import tempfile
from pathlib import Path

from sphinx.application import Sphinx
from sphinx.locale import get_translation

HEADER = 'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'

def run():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        messages = src / 'locale' / 'da_DK' / 'LC_MESSAGES'
        hidden = messages / '.hidden'
        hidden.mkdir(parents=True)
        (src / 'conf.py').write_text("master_doc = 'index'\nlanguage = 'da_DK'\nlocale_dirs = ['locale']\ngettext_auto_build = True\n", encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n', encoding='utf-8')
        (messages / 'sphinx.po').write_text(HEADER + 'msgid "Fig. %s"\nmsgstr "Foobar %s"\n', encoding='utf-8')
        (hidden / 'sphinx.po').write_text(HEADER + 'msgid "Fig. %s"\nmsgstr "Hidden %s"\n', encoding='utf-8')
        (messages / 'sphinx.js').write_text('Documentation.addTranslations({"messages": {}, "plural_expr": "0", "locale": "da_DK"});\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'html', status=None, warning=None)
        translate = get_translation('sphinx')
        observe('figure_translation', translate('Fig. %s'))
        observe('listing_translation', translate('Listing %s'))
        observe('main_mo_created', (messages / 'sphinx.mo').is_file())
        observe('hidden_mo_created', (hidden / 'sphinx.mo').exists())

case('country_code_with_dotdir_and_js', run)
