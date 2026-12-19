from desa_obs import case, observe
import tempfile
from pathlib import Path

from sphinx.application import Sphinx
from sphinx.locale import get_translation
from sphinx.util.i18n import CatalogInfo

def run():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        messages = src / 'translations' / 'da' / 'LC_MESSAGES'
        messages.mkdir(parents=True)
        po = messages / 'sphinx.po'
        po.write_text('msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\nmsgid "Fig. %s"\nmsgstr "Precompiled figure %s"\n', encoding='utf-8')
        CatalogInfo(str(messages), 'sphinx', 'utf-8').write_mo('da')
        po.unlink()
        (src / 'conf.py').write_text("master_doc = 'index'\nlanguage = 'da'\nlocale_dirs = ['translations']\ngettext_auto_build = False\n", encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'html', status=None, warning=None)
        observe('figure_translation', get_translation('sphinx')('Fig. %s'))

case('load_precompiled_project_catalog', lambda: run())