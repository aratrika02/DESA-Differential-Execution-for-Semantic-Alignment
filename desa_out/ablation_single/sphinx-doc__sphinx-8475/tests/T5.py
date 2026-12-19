from desa_obs import case, observe
import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from requests import Response
from requests.adapters import HTTPAdapter
from sphinx.application import Sphinx

URL = 'http://loop.example.invalid/'

def run():
    methods = []

    def send(adapter, request, **kwargs):
        methods.append(request.method)
        response = Response()
        response.request = request
        response.url = request.url
        response._content_consumed = True
        if request.method == 'HEAD':
            response.status_code = 302
            response.headers['Location'] = URL
            response._content = b''
        else:
            response.status_code = 200
            response.headers['Content-Type'] = 'text/html; charset=utf-8'
            response._content = b'<html><body><a id="top" name="top">Top</a></body></html>'
        return response

    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        out = root / '_out'
        (root / 'conf.py').write_text('', encoding='utf-8')
        (root / 'index.rst').write_text('Links\n=====\n\n`Example <%s#top>`_\n' % URL, encoding='utf-8')
        with patch.object(HTTPAdapter, 'send', send):
            app = Sphinx(str(root), str(root), str(out), str(root / '_doctrees'), 'linkcheck',
                         confoverrides={'linkcheck_workers': 1, 'linkcheck_anchors': True},
                         status=StringIO(), warning=StringIO())
            app.builder.build_all()
        observe('get_only', bool(methods) and all(method == 'GET' for method in methods))
        observe('link_status', json.loads((out / 'output.json').read_text())['status'])
        observe('build_status', app.statuscode)

case('anchor_get', lambda: run())