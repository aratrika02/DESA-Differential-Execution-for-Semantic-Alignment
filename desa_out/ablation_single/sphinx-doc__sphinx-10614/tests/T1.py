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
        (src / 'conf.py').write_text("import os, sys\nsys.path.insert(0, os.path.abspath('.'))\nextensions = ['sphinx.ext.autodoc', 'sphinx.ext.graphviz', 'sphinx.ext.inheritance_diagram']\ngraphviz_output_format = 'svg'\nmaster_doc = 'index'\n")
        (pkg / '__init__.py').write_text('')
        (pkg / 'my_module.py').write_text('class MyClass1:\n    pass\n\nclass MyClass2(MyClass1):\n    pass\n')
        (src / 'index.rst').write_text('Root\n====\n\n.. toctree::\n\n   my_package/index\n')
        (pkg / 'index.rst').write_text('Nested\n======\n\n.. toctree::\n\n   my_class_1\n   my_class_2\n\n.. inheritance-diagram:: my_package.my_module.MyClass1 my_package.my_module.MyClass2\n   :parts: 1\n')
        for i in (1, 2):
            (pkg / f'my_class_{i}.rst').write_text(f'Class {i}\n=======\n\n.. py:class:: my_package.my_module.MyClass{i}\n')
        Sphinx(str(src), str(src), str(out), str(Path(tmp) / 'doctrees'), 'html', status=None, warning=io.StringIO(), freshenv=True).build()
        page = 'my_package/index.html'
        html = (out / page).read_text(encoding='utf8')
        data = re.search(r'<object\b[^>]*\bdata="([^"]+)"', html).group(1)
        svg_url = urljoin('https://docs.invalid/docs_build/' + page, data)
        svg = out / posixpath.relpath(unquote(urlsplit(svg_url).path), '/docs_build')
        links = set()
        for a in ET.parse(svg).findall('.//{http://www.w3.org/2000/svg}a'):
            href = a.get('{http://www.w3.org/1999/xlink}href', a.get('href', ''))
            dest = urlsplit(urljoin(svg_url, href))
            fragment = unquote(dest.fragment)
            if dest.netloc == 'docs.invalid' and fragment.startswith('my_package.my_module.'):
                links.add(posixpath.relpath(unquote(dest.path), '/docs_build') + '#' + fragment)
        return sorted(links)


case('class_destinations', lambda: run())
