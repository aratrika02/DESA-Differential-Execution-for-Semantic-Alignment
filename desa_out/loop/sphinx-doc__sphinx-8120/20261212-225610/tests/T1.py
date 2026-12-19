from desa_obs import case, observe
import re
import tempfile
from pathlib import Path

from sphinx.application import Sphinx

PO = 'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\nmsgid "Fig. %s"\nmsgstr "Foobar %s"\n\nmsgid "Listing %s"\nmsgstr "Whatever %s"\n'
CONF = "master_doc = 'index'\nlanguage = 'da'\nlocale_dirs = ['locale']\ngettext_auto_build = True\nnumfig = True\n"
RST = 'Test\n====\n\n.. figure:: image.svg\n\n   A figure caption.\n\n.. code-block:: python\n   :caption: Some code\n\n   print("hello")\n'

def run():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, out = root / 'src', root / 'out'
        messages = src / 'locale' / 'da' / 'LC_MESSAGES'
        messages.mkdir(parents=True)
        (src / 'conf.py').write_text(CONF, encoding='utf-8')
        (src / 'index.rst').write_text(RST, encoding='utf-8')
        (src / 'image.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>', encoding='utf-8')
        (messages / 'sphinx.po').write_text(PO, encoding='utf-8')
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'html', status=None, warning=None)
        app.build()
        observe('mo_created', (messages / 'sphinx.mo').is_file())
        numbers = re.findall(r'<span class="caption-number">(.*?)</span>', (out / 'index.html').read_text(encoding='utf-8'))
        observe('figure_label', numbers[0].strip())
        observe('listing_label', numbers[1].strip())

case('build_danish_captions', lambda: run())