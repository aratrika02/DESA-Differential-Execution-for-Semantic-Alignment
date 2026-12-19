from desa_obs import case, observe
import re
import tempfile
from html import unescape
from pathlib import Path

from sphinx.application import Sphinx


def build():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        messages = src / 'locale' / 'da' / 'LC_MESSAGES'
        messages.mkdir(parents=True)
        (messages / 'sphinx.po').write_text('''msgid ""
msgstr ""
"Project-Id-Version: test\\n"
"Content-Type: text/plain; charset=UTF-8\\n"
"Content-Transfer-Encoding: 8bit\\n"

msgid "Fig. %s"
msgstr "Foobar %s"

msgid "Listing %s"
msgstr "Whatever %s"
''', encoding='utf-8')
        (src / 'conf.py').write_text("master_doc = 'index'\nlanguage = 'da'\nlocale_dirs = ['locale']\ngettext_auto_build = True\nnumfig = True\n", encoding='utf-8')
        (src / 'image.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>', encoding='utf-8')
        (src / 'index.rst').write_text('''Test
====

.. figure:: image.svg

   A figure caption.

.. code-block:: python
   :caption: Some code

   print("hello")
''', encoding='utf-8')
        out = root / 'out'
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'html', status=None, warning=None)
        app.build()
        observe('compiled_catalog_exists', (messages / 'sphinx.mo').is_file())
        html = (out / 'index.html').read_text(encoding='utf-8')
        labels = re.findall(r'<span class="caption-number">(.*?)</span>', html)
        return sorted(' '.join(unescape(label).split()) for label in labels)


case('caption_labels', lambda: build())