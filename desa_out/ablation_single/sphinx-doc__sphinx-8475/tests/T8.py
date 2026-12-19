from desa_obs import case, observe
import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from requests.adapters import HTTPAdapter
from requests.exceptions import SSLError
from sphinx.application import Sphinx

URL = 'https://bad-certificate.example.invalid/'

def send(adapter, request, **kwargs):
    raise SSLError('[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed', request=request)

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
        observe('link_status', row['status'])
        observe('link_diagnostic', row['info'])

case('certificate_error', lambda: run())