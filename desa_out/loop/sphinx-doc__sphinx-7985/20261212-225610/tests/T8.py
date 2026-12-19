from desa_obs import case, observe
import io
import tempfile
from pathlib import Path
from unittest.mock import patch

import requests
from sphinx.application import Sphinx


def not_found(session, request, **kwargs):
    response = requests.Response()
    response.status_code = 404
    response.reason = 'Not Found'
    response.url = request.url
    response.request = request
    response.raw = io.BytesIO(b'')
    return response


def run():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, out = root / 'src', root / 'out'
        src.mkdir()
        (src / 'conf.py').write_text("master_doc = 'index'\nsource_suffix = '.rst'\n", encoding='utf-8')
        (src / 'index.rst').write_text('See external-link_.\n\n.. _external-link: https://example.invalid/missing\n', encoding='utf-8')
        with patch.object(requests.sessions.Session, 'send', not_found):
            app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'linkcheck', status=io.StringIO(), warning=io.StringIO(), freshenv=True)
            app.build()
        report = out / 'output.txt'
        observe('text_report', report.read_text(encoding='utf-8') if report.exists() else '')
        observe('build_status', app.statuscode)


case('linkcheck', lambda: run())
