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
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        src = tmp / 'docs_source'
        out = tmp / 'docs_build'
        (src / 'sub/deeper').mkdir(parents=True)
        (src / 'conf.py').write_text("extensions = ['sphinx.ext.graphviz']\ngraphviz_output_format = 'svg'\nmaster_doc = 'index'\n")
        dot = '\n.. graphviz::\n\n   digraph test { a [URL="index.html", target="_top"]; }\n'
        (src / 'index.rst').write_text('Root\n====\n\n.. toctree::\n\n   sub/index\n')
        (src / 'sub/index.rst').write_text('Nested\n======\n\n.. toctree::\n\n   deeper/index\n' + dot)
        (src / 'sub/deeper/index.rst').write_text('Deeper\n======\n' + dot)
        Sphinx(str(src), str(src), str(out), str(tmp / 'doctrees'), 'html', status=None, warning=io.StringIO(), freshenv=True).build()
        result = []
        for page in ('sub/index.html', 'sub/deeper/index.html'):
            html = (out / page).read_text(encoding='utf8')
            data = re.search(r'<object\b[^>]*\bdata="([^"]+)"', html).group(1)
            svg_url = urljoin('https://docs.invalid/docs_build/' + page, data)
            svg = out / posixpath.relpath(unquote(urlsplit(svg_url).path), '/docs_build')
            links = set()
            for a in ET.parse(svg).findall('.//{http://www.w3.org/2000/svg}a'):
                href = a.get('{http://www.w3.org/1999/xlink}href', a.get('href', ''))
                dest = urlsplit(urljoin(svg_url, href))
                if href and dest.netloc == 'docs.invalid':
                    path = unquote(dest.path)
                    if path.endswith('/'):
                        path += 'index.html'
                    relative = posixpath.relpath(path, '/docs_build')
                    if relative.startswith(tmp.name + '/'):
                        relative = '<tempdir>' + relative[len(tmp.name):]
                    links.add(relative)
            result.append(sorted(links))
        return result


case('nested_graphviz_destinations', lambda: run())
