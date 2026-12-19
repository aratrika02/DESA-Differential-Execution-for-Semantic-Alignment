from desa_obs import case, observe
import io
import posixpath
import re
import tempfile
from html import unescape
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from sphinx.application import Sphinx


def run():
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 'docs_source'
        out = Path(tmp) / 'docs_build'
        pkg = src / 'my_package'
        pkg.mkdir(parents=True)
        (src / 'conf.py').write_text("import os, sys\nsys.path.insert(0, os.path.abspath('.'))\nextensions = ['sphinx.ext.inheritance_diagram']\nmaster_doc = 'index'\n")
        (pkg / '__init__.py').write_text('')
        (pkg / 'my_module.py').write_text('class MyClass1:\n    pass\n\nclass MyClass2(MyClass1):\n    pass\n')
        (src / 'index.rst').write_text('Root\n====\n\n.. toctree::\n\n   my_package/index\n')
        (pkg / 'index.rst').write_text('Nested\n======\n\n.. toctree::\n\n   my_class_1\n   my_class_2\n\n.. inheritance-diagram:: my_package.my_module.MyClass1 my_package.my_module.MyClass2\n   :parts: 1\n')
        for i in (1, 2):
            (pkg / f'my_class_{i}.rst').write_text(f'Class {i}\n=======\n\n.. py:class:: my_package.my_module.MyClass{i}\n')
        Sphinx(str(src), str(src), str(out), str(Path(tmp) / 'doctrees'), 'html', status=None, warning=io.StringIO(), freshenv=True).build()
        page = 'my_package/index.html'
        html = (out / page).read_text(encoding='utf8')
        map_name = re.search(r'<img\b[^>]*\busemap="#([^"]+)"', html).group(1)
        areas = re.search(r'<map\b[^>]*\bname="' + re.escape(map_name) + r'"[^>]*>(.*?)</map>', html, re.S).group(1)
        links = set()
        for href in re.findall(r'<area\b[^>]*\bhref="([^"]+)"', areas):
            dest = urlsplit(urljoin('https://docs.invalid/docs_build/' + page, unescape(href)))
            fragment = unquote(dest.fragment)
            if dest.netloc == 'docs.invalid' and fragment.startswith('my_package.my_module.'):
                links.add(posixpath.relpath(unquote(dest.path), '/docs_build') + '#' + fragment)
        return sorted(links)


case('png_map_destinations', lambda: run())
