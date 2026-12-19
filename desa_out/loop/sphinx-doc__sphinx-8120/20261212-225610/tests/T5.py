from desa_obs import case, observe
import re
import tempfile
from pathlib import Path

from sphinx.application import Sphinx

CONF = "master_doc = 'index'\nlanguage = 'da'\nlocale_dirs = ['locale']\ngettext_auto_build = True\nnumfig = True\nnumfig_format = {'code-block': 'Configured listing %s'}\n"
RST = 'Test\n====\n\n.. code-block:: python\n   :caption: Some code\n\n   print("hello")\n'

def run():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, out = root / 'src', root / 'out'
        messages = src / 'locale' / 'da' / 'LC_MESSAGES'
        messages.mkdir(parents=True)
        (src / 'conf.py').write_text(CONF, encoding='utf-8')
        (src / 'index.rst').write_text(RST, encoding='utf-8')
        (messages / 'sphinx.po').write_text('msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\nmsgid "Listing %s"\nmsgstr "Whatever %s"\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'html', status=None, warning=None)
        app.build()
        numbers = re.findall(r'<span class="caption-number">(.*?)</span>', (out / 'index.html').read_text(encoding='utf-8'))
        observe('listing_label', numbers[0].strip())

case('build_with_explicit_listing_format', lambda: run())