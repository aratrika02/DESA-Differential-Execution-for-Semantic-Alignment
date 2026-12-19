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
        for directory, msgid, msgstr in [('figure-locale', 'Fig. %s', 'Project illustration %s'), ('code-locale', 'Listing %s', 'Project example %s')]:
            messages = src / directory / 'da' / 'LC_MESSAGES'
            messages.mkdir(parents=True)
            (messages / 'sphinx.po').write_text(HEADER + f'msgid "{msgid}"\nmsgstr "{msgstr}"\n', encoding='utf-8')
        (src / 'conf.py').write_text("master_doc = 'index'\nlanguage = 'da'\nlocale_dirs = ['figure-locale', 'code-locale']\ngettext_auto_build = True\n", encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'html', status=None, warning=None)
        translate = get_translation('sphinx')
        observe('figure_translation', translate('Fig. %s'))
        observe('listing_translation', translate('Listing %s'))

case('load_two_project_locale_dirs', lambda: run())