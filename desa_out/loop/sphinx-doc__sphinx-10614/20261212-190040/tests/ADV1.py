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
            'extensions = ["sphinx.ext.graphviz"]\n'
            'graphviz_output_format = "svg"\nmaster_doc = "index"\n', encoding='utf-8')
        (src / 'index.rst').write_text('Root\n====\n\n.. toctree::\n\n   my_package/index\n', encoding='utf-8')
        (pkg / 'index.rst').write_text(
            'Nested\n======\n\n.. graphviz::\n\n'
            '   digraph example {\n'
            '      external [label="Sphinx", href="https://www.sphinx-doc.org/", target="_top"];\n'
            '      local [label="Home", URL="index.html", target="_top"];\n'
            '      external -> local;\n   }\n', encoding='utf-8')
        Sphinx(str(src), str(src), str(out), str(tmp / 'doctrees'), 'html',
               status=None, warning=io.StringIO(), freshenv=True).build()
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
        observe('local_destinations', sorted(u for u in links if urlsplit(u).netloc == 'example.test'))
        observe('external_destinations', sorted(u for u in links if urlsplit(u).netloc != 'example.test'))


case('nested_graphviz_svg', lambda: run())
