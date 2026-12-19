from desa_obs import case, observe
import io
import os
import sys
import tempfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote

sys.dont_write_bytecode = True
from sphinx.application import Sphinx


class Obj(HTMLParser):
    data = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'object' and attrs.get('type') == 'image/svg+xml':
            self.data = attrs.get('data')


def run():
    with tempfile.TemporaryDirectory() as d:
        tmp = os.path.realpath(d)
        src = os.path.join(tmp, 'src')
        out = os.path.join(tmp, 'build')
        os.makedirs(os.path.join(src, 'sub'))
        with open(os.path.join(src, 'conf.py'), 'w') as f:
            f.write('extensions = ["sphinx.ext.graphviz"]\n'
                    'graphviz_output_format = "svg"\nmaster_doc = "index"\n')
        with open(os.path.join(src, 'index.rst'), 'w') as f:
            f.write('Root\n====\n\n.. toctree::\n\n   sub/index\n')
        with open(os.path.join(src, 'sub', 'g.dot'), 'w') as f:
            f.write('digraph G {\n  a [label="Home", URL="index.html", target="_top"];\n}\n')
        with open(os.path.join(src, 'sub', 'index.rst'), 'w') as f:
            f.write('Sub\n===\n\n.. graphviz:: g.dot\n')
        Sphinx(src, src, out, os.path.join(tmp, 'doctrees'), 'html',
               status=None, warning=io.StringIO(), freshenv=True).build()
        page = os.path.join(out, 'sub', 'index.html')
        p = Obj()
        with open(page, encoding='utf-8') as f:
            p.feed(f.read())
        svg = os.path.normpath(os.path.join(os.path.dirname(page), unquote(p.data)))
        links = []
        for a in ET.parse(svg).iter('{http://www.w3.org/2000/svg}a'):
            h = a.get('{http://www.w3.org/1999/xlink}href', a.get('href'))
            if h is not None:
                links.append(h)
        ok = True
        for h in links:
            sp = urlsplit(h)
            if sp.netloc or sp.scheme:
                continue
            target = os.path.normpath(os.path.join(os.path.dirname(svg), unquote(sp.path)))
            inside = target.startswith(os.path.normpath(out) + os.sep)
            if not (inside and os.path.isfile(target)):
                ok = False
        observe('link_count', len(links))
        observe('all_links_resolve', ok and len(links) > 0)


case('nested_plain_graphviz_file', lambda: run())
