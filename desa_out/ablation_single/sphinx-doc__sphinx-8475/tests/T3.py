from desa_obs import case, observe
import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from requests import Response
from requests.adapters import HTTPAdapter
from sphinx.application import Sphinx

URL = 'http://loop.example.invalid/failing'

def send(adapter, request, **kwargs):
    response = Response()
    response.request = request
    response.url = request.url
    response._content = b''
    response._content_consumed = True
    if request.method == 'HEAD':
        response.status_code = 302
        response.headers['Location'] = URL
    else:
        response.status_code = 500
        response.reason = 'Internal Server Error'
    return response

def run():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        out = root / '_out'
        (root / 'conf.py').write_text('', encoding='utf-8')
        (root / 'index.rst').write_text('Links\n=====\n\n`Example <%s>`_\n' % URL, encoding='utf-8')
        with patch.object(HTTPAdapter, 'send', send):
            app = Sphinx(str(root), str(root), str(out), str(root / '_doctrees'), 'linkcheck',
                         confoverrides={'linkcheck_workers': 1}, status=StringIO(), warning=StringIO())
            app.builder.build_all()
        row = json.loads((out / 'output.json').read_text())
        observe('link_diagnostic', row['info'])
        observe('link_status', row['status'])
        observe('build_status', app.statuscode)

case('failing_get', lambda: run())