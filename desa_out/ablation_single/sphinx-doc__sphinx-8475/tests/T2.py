from desa_obs import case, observe
import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from requests import Response
from requests.adapters import HTTPAdapter
from sphinx.application import Sphinx

URL = 'https://idr.openmicroscopy.org/webclient/?show=well-119093'
TARGET = 'https://idr.openmicroscopy.org/webclient/?redirected=1'

def send(adapter, request, **kwargs):
    response = Response()
    response.request = request
    response.url = request.url
    response._content = b''
    response._content_consumed = True
    if request.method == 'HEAD':
        response.status_code = 302
        response.headers['Location'] = URL
    elif request.url == URL:
        response.status_code = 302
        response.headers['Location'] = TARGET
    else:
        response.status_code = 204
    return response

def run():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        out = root / '_out'
        (root / 'conf.py').write_text('', encoding='utf-8')
        (root / 'index.rst').write_text('Images\n======\n\n.. image:: %s\n' % URL, encoding='utf-8')
        with patch.object(HTTPAdapter, 'send', send):
            app = Sphinx(str(root), str(root), str(out), str(root / '_doctrees'), 'linkcheck',
                         confoverrides={'linkcheck_workers': 1}, status=StringIO(), warning=StringIO())
            app.builder.build_all()
        row = next(row for row in map(json.loads, (out / 'output.json').read_text().splitlines()) if row['uri'] == URL)
        observe('link_status', row['status'])
        observe('destination', row['info'])
        observe('redirect_code', row['code'])

case('redirected_image', lambda: run())