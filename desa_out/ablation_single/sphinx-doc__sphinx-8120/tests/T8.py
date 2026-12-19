from desa_obs import case, observe
import tempfile
from pathlib import Path

from sphinx.application import Sphinx


def read_js_catalog():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        locales = src / 'locale'
        messages = locales / 'de' / 'LC_MESSAGES'
        messages.mkdir(parents=True)
        (messages / 'sphinx.js').write_text('/* project JavaScript catalog */\n', encoding='utf-8')
        (src / 'conf.py').write_text("master_doc = 'index'\nlanguage = 'de'\nlocale_dirs = {!r}\n".format([str(locales)]), encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'html', status=None, warning=None)
        selected = app.builder._get_translations_js()
        return Path(selected).read_text(encoding='utf-8') if selected else None


case('selected_js_contents', lambda: read_js_catalog())