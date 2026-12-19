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
    calls = []

    def send(adapter, request, **kwargs):
        calls.append((request.method, request.url))
        response = Response()
        response.request = request
        response.url = request.url
        response._content = b''
        response._content_consumed = True
        if request.method == 'HEAD':
            response.status_code = 302
            response.headers['Location'] = URL
        else:
            response.status_code = 200
        return response

    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        out = root / '_out'
        (root / 'conf.py').write_text('', encoding='utf-8')
        (root / 'index.rst').write_text('Links\n=====\n\n`Example <%s>`_\n' % URL, encoding='utf-8')
        with patch.object(HTTPAdapter, 'send', send):
            app = Sphinx(str(root), str(root), str(out), str(root / '_doctrees'), 'linkcheck',
                         confoverrides={'linkcheck_workers': 1}, status=StringIO(), warning=StringIO())
            app.builder.build_all()
        observe('get_after_head', bool(calls and calls[0] == ('HEAD', URL) and ('GET', URL) in calls[1:]))
        observe('link_status', json.loads((out / 'output.json').read_text())['status'])
        observe('text_report', (out / 'output.txt').read_text())
        observe('build_status', app.statuscode)

case('linkcheck', lambda: run())