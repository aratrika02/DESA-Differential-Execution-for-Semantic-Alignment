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
        (src / 'guide').mkdir(parents=True)
        (src / 'conf.py').write_text("extensions = ['sphinx.ext.graphviz']\ngraphviz_output_format = 'svg'\nmaster_doc = 'index'\n")
        (src / 'index.rst').write_text('Root\n====\n\n.. toctree::\n\n   guide/index\n')
        (src / 'guide/index.rst').write_text('Guide\n=====\n\n.. graphviz::\n\n   digraph example {\n     a [label="sphinx", href="https://www.sphinx-doc.org/", target="_top"];\n     b [label="other"];\n     a -> b;\n   }\n')
        Sphinx(str(src), str(src), str(out), str(Path(tmp) / 'doctrees'), 'html', status=None, warning=io.StringIO(), freshenv=True).build()
        page = 'guide/index.html'
        html = (out / page).read_text(encoding='utf8')
        data = re.search(r'<object\b[^>]*\bdata="([^"]+)"', html).group(1)
        svg_url = urljoin('https://docs.invalid/docs_build/' + page, data)
        svg = out / posixpath.relpath(unquote(urlsplit(svg_url).path), '/docs_build')
        links = set()
        for a in ET.parse(svg).findall('.//{http://www.w3.org/2000/svg}a'):
            href = a.get('{http://www.w3.org/1999/xlink}href', a.get('href', ''))
            if href:
                links.add(urljoin(svg_url, href))
        return sorted(links)


case('external_destination', lambda: run())
