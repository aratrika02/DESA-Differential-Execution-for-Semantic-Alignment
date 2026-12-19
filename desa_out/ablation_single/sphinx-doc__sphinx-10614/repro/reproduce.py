"""Reproduce: sphinx.ext.inheritance_diagram generates broken links in SVG output
for documents that are not in the source root directory.

The SVG is embedded with an <object> tag, so the links inside the SVG file are
resolved by the browser relative to the *SVG file* (in _images/), not relative
to the HTML page that embeds it.  For a nested document the generated hrefs are
missing the document's own directory, so they point to non-existent pages (404).
"""

import io
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

from sphinx.application import Sphinx

tmp = Path(tempfile.mkdtemp(prefix='sphinx_svg_bug_'))
src = tmp / 'docs_source'
out = tmp / 'docs_build'
doctree = tmp / 'doctrees'
src.mkdir()

(src / 'conf.py').write_text(
    "import os\n"
    "import sys\n"
    "sys.path.insert(0, os.path.abspath('.'))\n"
    "extensions = ['sphinx.ext.autodoc', 'sphinx.ext.graphviz',\n"
    "              'sphinx.ext.inheritance_diagram']\n"
    "graphviz_output_format = 'svg'\n"
    "master_doc = 'index'\n"
)

(src / 'my_package').mkdir()
(src / 'my_package' / '__init__.py').write_text('')
(src / 'my_package' / 'my_module.py').write_text(
    "class MyClass1:\n"
    "    pass\n"
    "\n"
    "\n"
    "class MyClass2(MyClass1):\n"
    "    pass\n"
)

# Root document: contains an inheritance diagram too.
(src / 'index.rst').write_text(
    "Root\n"
    "====\n"
    "\n"
    ".. toctree::\n"
    "\n"
    "   my_package/index\n"
    "\n"
    ".. inheritance-diagram:: my_package.my_module.MyClass1 my_package.my_module.MyClass2\n"
    "   :parts: 1\n"
)

# Nested document: the case from the issue report.
(src / 'my_package' / 'index.rst').write_text(
    "Nested\n"
    "======\n"
    "\n"
    ".. toctree::\n"
    "\n"
    "   my_class_1\n"
    "   my_class_2\n"
    "\n"
    ".. inheritance-diagram:: my_package.my_module.MyClass1 my_package.my_module.MyClass2\n"
    "   :parts: 1\n"
)

(src / 'my_package' / 'my_class_1.rst').write_text(
    "MyClass1\n"
    "========\n"
    "\n"
    ".. py:class:: my_package.my_module.MyClass1\n"
)

(src / 'my_package' / 'my_class_2.rst').write_text(
    "MyClass2\n"
    "========\n"
    "\n"
    ".. py:class:: my_package.my_module.MyClass2\n"
)

warnings = io.StringIO()
app = Sphinx(str(src), str(src), str(out), str(doctree), 'html',
             status=None, warning=warnings, freshenv=True)
app.build()
if warnings.getvalue().strip():
    print('build warnings:')
    print(warnings.getvalue())

ns = {'svg': 'http://www.w3.org/2000/svg',
      'xlink': 'http://www.w3.org/1999/xlink'}
href_name = '{http://www.w3.org/1999/xlink}href'

outdir = os.path.abspath(str(out))


def show(p):
    return os.path.relpath(p, outdir)


problems = []
for page in ('index.html', 'my_package/index.html'):
    html = (out / page).read_text()
    m = re.search(r'<object data="([^"]+\.svg)"', html)
    if m is None:
        raise RuntimeError('no inheritance diagram <object> found in ' + page)
    svg = os.path.abspath(os.path.join(os.path.dirname(str(out / page)), m.group(1)))
    print()
    print('page %s embeds %s' % (page, show(svg)))
    for a in ET.parse(svg).getroot().findall('.//svg:a[@xlink:href]', ns):
        href = a.attrib[href_name]
        # The browser resolves the href relative to the SVG file itself.
        path_part = urlsplit(href).path
        target = os.path.abspath(os.path.join(os.path.dirname(svg), path_part))
        exists = os.path.exists(target)
        print('  href=%r -> %s (exists=%s)' % (href, show(target), exists))
        if not exists:
            problems.append((page, href, show(target)))

print()
nested_problems = [p for p in problems if p[0] == 'my_package/index.html']
if nested_problems:
    print('Broken links in the SVG embedded in the nested page '
          '(resolved relative to the SVG file):')
    for page, href, target in nested_problems:
        print('  page %s: href %r resolves to %r which does not exist'
              % (page, href, target))
    print('BUG_REPRODUCED')
else:
    print('all links in the SVG embedded in the nested page resolve to '
          'existing pages')
    print('BUG_NOT_REPRODUCED')
