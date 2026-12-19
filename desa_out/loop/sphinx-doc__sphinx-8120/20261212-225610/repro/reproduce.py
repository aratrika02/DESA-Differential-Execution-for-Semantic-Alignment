"""Reproduce: locale/<lang>/LC_MESSAGES/sphinx.po in the source dir is ignored.

A project with ``language = 'da'`` and ``locale_dirs = ['locale']`` provides its
own ``locale/da/LC_MESSAGES/sphinx.po`` overriding ``Fig. %s`` and
``Listing %s``.  The .mo file is built (gettext_auto_build), but the built-in
Sphinx ``da`` translation wins, so the captions stay "figur 1" / "Kildekode 1"
instead of the user's "Foobar 1" / "Whatever 1".
"""
import os
import re
import shutil
import tempfile

from sphinx.application import Sphinx

PO_CONTENT = '''msgid ""
msgstr ""
"Project-Id-Version: test\\n"
"Content-Type: text/plain; charset=UTF-8\\n"
"Content-Transfer-Encoding: 8bit\\n"

msgid "Fig. %s"
msgstr "Foobar %s"

msgid "Listing %s"
msgstr "Whatever %s"
'''

CONF_PY = '''\
master_doc = 'index'
language = 'da'
locale_dirs = ['locale']
gettext_auto_build = True
numfig = True
'''

INDEX_RST = '''\
Test
====

.. figure:: https://example.com/image.png

   A figure caption.

.. code-block:: python
   :caption: Some code

   print("hello")
'''

tmpdir = tempfile.mkdtemp(prefix='sphinx-locale-override-')
try:
    srcdir = os.path.join(tmpdir, 'src')
    outdir = os.path.join(tmpdir, 'out')
    doctreedir = os.path.join(tmpdir, 'doctrees')
    os.makedirs(srcdir)
    os.makedirs(os.path.join(srcdir, 'locale', 'da', 'LC_MESSAGES'))

    with open(os.path.join(srcdir, 'conf.py'), 'w', encoding='utf-8') as f:
        f.write(CONF_PY)
    with open(os.path.join(srcdir, 'index.rst'), 'w', encoding='utf-8') as f:
        f.write(INDEX_RST)
    po_path = os.path.join(srcdir, 'locale', 'da', 'LC_MESSAGES', 'sphinx.po')
    with open(po_path, 'w', encoding='utf-8') as f:
        f.write(PO_CONTENT)

    app = Sphinx(srcdir, srcdir, outdir, doctreedir, 'html', status=None, warning=None)
    app.build()

    mo_path = os.path.join(srcdir, 'locale', 'da', 'LC_MESSAGES', 'sphinx.mo')
    print('user sphinx.mo created:', os.path.exists(mo_path))

    with open(os.path.join(outdir, 'index.html'), encoding='utf-8') as f:
        html = f.read()
    numbers = re.findall(r'<span class="caption-number">(.*?)</span>', html)
    print('caption numbers found:', numbers)

    figure_ok = any('Foobar 1' in n for n in numbers)
    listing_ok = any('Whatever 1' in n for n in numbers)
    print('figure caption uses user translation (Foobar 1):', figure_ok)
    print('code-block caption uses user translation (Whatever 1):', listing_ok)

    if figure_ok and listing_ok:
        print('BUG_NOT_REPRODUCED')
    else:
        print('BUG_REPRODUCED')
finally:
    shutil.rmtree(tmpdir, ignore_errors=True)
