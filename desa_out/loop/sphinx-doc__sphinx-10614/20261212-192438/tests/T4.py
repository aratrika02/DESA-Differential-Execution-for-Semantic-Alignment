from desa_obs import case, observe
import io
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

sys.dont_write_bytecode = True
from sphinx.application import Sphinx


class ImageMaps(HTMLParser):
    def __init__(self):
        super().__init__()
        self.used = set()
        self.areas = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'img' and attrs.get('usemap') and urlsplit(attrs.get('src', '')).path.endswith('.png'):
            self.used.add(attrs['usemap'].lstrip('#'))
        elif tag == 'map':
            self.current = attrs.get('name') or attrs.get('id')
        elif tag == 'area' and self.current and attrs.get('href'):
            self.areas.append((self.current, attrs['href']))

    def handle_endtag(self, tag):
        if tag == 'map':
            self.current = None


def run():
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        src, out = tmp / 'docs_source', tmp / 'docs_build'
        pkg = src / 'my_package'
        pkg.mkdir(parents=True)
        (src / 'conf.py').write_text(
            'import os, sys\nsys.path.insert(0, os.path.abspath("."))\n'
            'extensions = ["sphinx.ext.autodoc", "sphinx.ext.graphviz", "sphinx.ext.inheritance_diagram"]\n'
            'master_doc = "index"\n', encoding='utf-8')
        (pkg / '__init__.py').write_text('', encoding='utf-8')
        (pkg / 'my_module.py').write_text('class MyClass1: pass\n', encoding='utf-8')
        (src / 'index.rst').write_text('Root\n====\n\n.. toctree::\n\n   my_package/index\n', encoding='utf-8')
        (pkg / 'index.rst').write_text(
            'Nested\n======\n\n.. toctree::\n\n   my_class_1\n\n'
            '.. inheritance-diagram:: my_package.my_module.MyClass1\n', encoding='utf-8')
        (pkg / 'my_class_1.rst').write_text('MyClass1\n========\n\n.. py:class:: my_package.my_module.MyClass1\n', encoding='utf-8')
        Sphinx(str(src), str(src), str(out), str(tmp / 'doctrees'), 'html',
               status=None, warning=io.StringIO(), freshenv=True).build()
        parser = ImageMaps()
        page = 'my_package/index.html'
        parser.feed((out / page).read_text(encoding='utf-8'))
        page_url = 'https://example.test/docs_build/' + page
        return sorted({unquote(urljoin(page_url, href)) for name, href in parser.areas if name in parser.used})


case('png_map_destinations', lambda: run())