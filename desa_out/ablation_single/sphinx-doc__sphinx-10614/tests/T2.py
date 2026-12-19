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
        pkg = src / 'my_package'
        pkg.mkdir(parents=True)
        (src / 'conf.py').write_text("import os, sys\nsys.path.insert(0, os.path.abspath('.'))\nextensions = ['sphinx.ext.inheritance_diagram']\ngraphviz_output_format = 'svg'\nmaster_doc = 'index'\n")
        (pkg / '__init__.py').write_text('')
        (pkg / 'my_module.py').write_text('class MyClass1:\n    pass\n')
        (src / 'index.rst').write_text('Root\n====\n\n.. toctree::\n\n   my_package/my_class_1\n\n.. inheritance-diagram:: my_package.my_module.MyClass1\n   :parts: 1\n')
        (pkg / 'my_class_1.rst').write_text('Class 1\n=======\n\n.. py:class:: my_package.my_module.MyClass1\n')
        Sphinx(str(src), str(src), str(out), str(Path(tmp) / 'doctrees'), 'html', status=None, warning=io.StringIO(), freshenv=True).build()
        html = (out / 'index.html').read_text(encoding='utf8')
        data = re.search(r'<object\b[^>]*\bdata="([^"]+)"', html).group(1)
        svg_url = urljoin('https://docs.invalid/docs_build/index.html', data)
        svg = out / posixpath.relpath(unquote(urlsplit(svg_url).path), '/docs_build')
        links = set()
        for a in ET.parse(svg).findall('.//{http://www.w3.org/2000/svg}a'):
            href = a.get('{http://www.w3.org/1999/xlink}href', a.get('href', ''))
            dest = urlsplit(urljoin(svg_url, href))
            if dest.netloc == 'docs.invalid' and unquote(dest.fragment) == 'my_package.my_module.MyClass1':
                links.add(posixpath.relpath(unquote(dest.path), '/docs_build') + '#' + unquote(dest.fragment))
        return sorted(links)


case('root_diagram_destination', lambda: run())
