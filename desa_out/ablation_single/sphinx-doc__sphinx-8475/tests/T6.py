from desa_obs import case, observe
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from requests import Response
from requests.adapters import HTTPAdapter
from sphinx.application import Sphinx

URL = 'http://redirect.example.invalid/'
TARGET = URL + '?redirected=1'

def run():
    calls = []

    def send(adapter, request, **kwargs):
        calls.append([request.method, request.url])
        response = Response()
        response.request = request
        response.url = request.url
        response._content = b''
        response._content_consumed = True
        if request.method == 'HEAD':
            response.status_code = 405
            response.reason = 'Method Not Allowed'
        elif request.url == URL:
            response.status_code = 302
            response.headers['Location'] = TARGET
        else:
            response.status_code = 204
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
        observe('requests', calls)
        observe('text_report', (out / 'output.txt').read_text())

case('fallback_after_405', lambda: run())