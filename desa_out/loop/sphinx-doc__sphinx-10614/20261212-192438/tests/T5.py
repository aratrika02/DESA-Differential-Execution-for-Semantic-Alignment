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
            self.data = attrs.get('data')


def run():
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        src, out = tmp / 'docs_source', tmp / 'docs_build'
        src.mkdir()
        (src / 'conf.py').write_text(
            'import os, sys\nsys.path.insert(0, os.path.abspath("."))\n'
            'extensions = ["sphinx.ext.autodoc", "sphinx.ext.graphviz", "sphinx.ext.inheritance_diagram"]\n'
            'graphviz_output_format = "svg"\nmaster_doc = "index"\n', encoding='utf-8')
        (src / 'diag_sample.py').write_text('class Foo: pass\n', encoding='utf-8')
        (src / 'index.rst').write_text(
            'Root\n====\n\n.. inheritance-diagram:: diag_sample.Foo\n   :caption: Test Foo!\n', encoding='utf-8')
        Sphinx(str(src), str(src), str(out), str(tmp / 'doctrees'), 'html',
               status=None, warning=io.StringIO(), freshenv=True).build()
        embed = Diagram()
        embed.feed((out / 'index.html').read_text(encoding='utf-8'))
        if not embed.data:
            return False
        svg_url = urljoin('https://example.test/docs_build/index.html', embed.data)
        svg = out / posixpath.relpath(unquote(urlsplit(svg_url).path), '/docs_build')
        return svg.is_file() and ET.parse(svg).getroot().tag == '{http://www.w3.org/2000/svg}svg'


case('embedded_svg', lambda: run())