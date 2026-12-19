from desa_obs import case, observe
import io
import posixpath
import re
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from sphinx.application import Sphinx


def run():
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 'docs_source'
        out = Path(tmp) / 'docs_build'
        assets = src / '_static' / 'images'
        assets.mkdir(parents=True)
        (assets / 'test.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>')
        (src / 'conf.py').write_text("extensions = ['sphinx.ext.graphviz']\ngraphviz_output_format = 'svg'\nhtml_static_path = ['_static']\nmaster_doc = 'index'\n")
        (src / 'index.rst').write_text('Root\n====\n\n.. _graphviz:\n\nLinks\n-----\n\n.. graphviz::\n\n   digraph test {\n     foo [URL="#graphviz", target="_parent"];\n     bar [URL="./_static/images/test.svg", target="_parent"];\n   }\n')
        Sphinx(str(src), str(src), str(out), str(Path(tmp) / 'doctrees'), 'html', status=None, warning=io.StringIO(), freshenv=True).build()
        html = (out / 'index.html').read_text(encoding='utf8')
        data = re.search(r'<object\b[^>]*\bdata="([^"]+)"', html).group(1)
        svg_url = urljoin('https://docs.invalid/docs_build/index.html', data)
        svg = out / posixpath.relpath(unquote(urlsplit(svg_url).path), '/docs_build')
        links = set()
        for a in ET.parse(svg).findall('.//{http://www.w3.org/2000/svg}a'):
            href = a.get('{http://www.w3.org/1999/xlink}href', a.get('href', ''))
            dest = urlsplit(urljoin(svg_url, href))
            if dest.netloc == 'docs.invalid':
                path = unquote(dest.path)
                if path.endswith('/'):
                    path += 'index.html'
                links.add(posixpath.relpath(path, '/docs_build') + ('#' + unquote(dest.fragment) if dest.fragment else ''))
        return sorted(links)


case('local_graphviz_destinations', lambda: run())
