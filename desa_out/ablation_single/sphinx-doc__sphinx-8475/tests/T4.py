from desa_obs import case, observe
import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from requests import Response
from requests.adapters import HTTPAdapter
from sphinx.application import Sphinx

URL = 'http://loop.example.invalid/retry'

def run():
    gets = 0

    def send(adapter, request, **kwargs):
        nonlocal gets
        response = Response()
        response.request = request
        response.url = request.url
        response._content = b''
        response._content_consumed = True
        if request.method == 'HEAD':
            response.status_code = 302
            response.headers['Location'] = URL
        else:
            gets += 1
            response.status_code = 500 if gets == 1 else 200
        return response

    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        out = root / '_out'
        (root / 'conf.py').write_text('', encoding='utf-8')
        (root / 'index.rst').write_text('Links\n=====\n\n`Example <%s>`_\n' % URL, encoding='utf-8')
        with patch.object(HTTPAdapter, 'send', send):
            app = Sphinx(str(root), str(root), str(out), str(root / '_doctrees'), 'linkcheck',
                         confoverrides={'linkcheck_workers': 1, 'linkcheck_retries': 2},
                         status=StringIO(), warning=StringIO())
            app.builder.build_all()
        observe('link_status', json.loads((out / 'output.json').read_text())['status'])

case('retry_get', lambda: run())