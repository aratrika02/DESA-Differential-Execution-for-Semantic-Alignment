from desa_obs import case, observe
import tempfile
from pathlib import Path

from sphinx.application import Sphinx
from sphinx.locale import get_translation
from sphinx.util.i18n import CatalogInfo

HEADER = 'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
SOURCE = 'A project locale probe paragraph.'

def run():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, out = root / 'src', root / 'out'
        messages = src / 'locale' / 'da' / 'LC_MESSAGES'
        messages.mkdir(parents=True)
        (src / 'conf.py').write_text("master_doc = 'index'\nlanguage = 'da'\nlocale_dirs = ['locale']\ngettext_auto_build = True\n", encoding='utf-8')
        (src / 'index.rst').write_text(f'Test\n====\n\n{SOURCE}\n', encoding='utf-8')
        for domain, translation in [('sphinx', 'Local interface translation.'), ('index', 'Local document translation.')]:
            (messages / (domain + '.po')).write_text(HEADER + f'msgid "{SOURCE}"\nmsgstr "{translation}"\n', encoding='utf-8')
        CatalogInfo(str(messages), 'index', 'utf-8').write_mo('da')
        (messages / 'index.po').unlink()
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'html', status=None, warning=None)
        app.build()
        observe('internal_translation', get_translation('sphinx')(SOURCE))
        html = (out / 'index.html').read_text(encoding='utf-8')
        observe('document_translated', 'Local document translation.' in html and 'Local interface translation.' not in html)

case('build_with_separate_text_domains', lambda: run())