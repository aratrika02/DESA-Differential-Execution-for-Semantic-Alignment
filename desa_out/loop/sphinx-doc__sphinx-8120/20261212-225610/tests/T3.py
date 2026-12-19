from desa_obs import case, observe
import tempfile
from pathlib import Path

from sphinx.application import Sphinx
from sphinx.locale import get_translation

def run():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        messages = src / 'locale' / 'da' / 'LC_MESSAGES'
        messages.mkdir(parents=True)
        (src / 'conf.py').write_text("master_doc = 'index'\nlanguage = 'da'\nlocale_dirs = ['locale']\ngettext_auto_build = True\n", encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n', encoding='utf-8')
        (messages / 'sphinx.po').write_text('msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\nmsgid "Fig. %s"\nmsgstr "Foobar %s"\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'html', status=None, warning=None)
        translate = get_translation('sphinx')
        observe('figure_translation', translate('Fig. %s'))
        observe('listing_translation', translate('Listing %s'))

case('load_partial_project_catalog', lambda: run())