from desa_obs import case, observe
import io
import posixpath
import sys
import tempfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

sys.dont_write_bytecode = True
from sphinx.application import Sphinx


class Diagram(HTMLParser):
    data = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'object' and attrs.get('type') == 'image/svg+xml':
            self.data = attrs['data']


def run():
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        src, out = tmp / 'docs_source', tmp / 'docs_build'
        pkg = src / 'my_package'
        pkg.mkdir(parents=True)
        (src / 'conf.py').write_text(
            'import os, sys\nsys.path.insert(0, os.path.abspath("."))\n'
            'extensions = ["sphinx.ext.autodoc", "sphinx.ext.graphviz", "sphinx.ext.inheritance_diagram"]\n'
            'graphviz_output_format = "svg"\nmaster_doc = "index"\n', encoding='utf-8')
        (pkg / '__init__.py').write_text('', encoding='utf-8')
        (pkg / 'my_module.py').write_text('class MyClass1: pass\nclass MyClass2(MyClass1): pass\n', encoding='utf-8')
        extra = ['p1', 'p2', 'p3', 'p4', 'p5', 'p6']
        (src / 'index.rst').write_text(
            'Root\n====\n\n.. toctree::\n\n   my_package/index\n' + ''.join('   %s\n' % e for e in extra),
            encoding='utf-8')
        for e in extra:
            (src / (e + '.rst')).write_text('%s\n%s\n\ntext\n' % (e, '=' * len(e)), encoding='utf-8')
        (pkg / 'index.rst').write_text(
            'Nested\n======\n\n.. toctree::\n\n   my_class_1\n   my_class_2\n\n'
            '.. inheritance-diagram:: my_package.my_module.MyClass1 my_package.my_module.MyClass2\n   :parts: 1\n',
            encoding='utf-8')
        for n in (1, 2):
            (pkg / f'my_class_{n}.rst').write_text(
                f'MyClass{n}\n========\n\n.. py:class:: my_package.my_module.MyClass{n}\n', encoding='utf-8')
        Sphinx(str(src), str(src), str(out), str(tmp / 'doctrees'), 'html',
               status=None, warning=io.StringIO(), freshenv=True, parallel=2).build()
        page = 'my_package/index.html'
        embed = Diagram()
        embed.feed((out / page).read_text(encoding='utf-8'))
        svg_url = urljoin('https://example.test/docs_build/' + page, embed.data)
        svg = out / posixpath.relpath(unquote(urlsplit(svg_url).path), '/docs_build')
        links = set()
        for a in ET.parse(svg).iter('{http://www.w3.org/2000/svg}a'):
            href = a.get('{http://www.w3.org/1999/xlink}href', a.get('href'))
            if href is not None:
                links.add(unquote(urljoin(svg_url, href)))
        for n in (1, 2):
            anchor = f'my_package.my_module.MyClass{n}'
            observe(f'class{n}_destinations', sorted(u for u in links if urlsplit(u).fragment == anchor))


case('parallel_nested_svg', lambda: run())
