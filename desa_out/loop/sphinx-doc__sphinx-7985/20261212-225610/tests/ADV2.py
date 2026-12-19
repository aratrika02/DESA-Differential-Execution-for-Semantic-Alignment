from desa_obs import case, observe
import io
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import requests
from sphinx.application import Sphinx


def redirected(session, request, **kwargs):
    first = requests.Response()
    first.status_code = 301
    first.reason = 'Moved Permanently'
    first.url = request.url
    first.raw = io.BytesIO(b'')
    response = requests.Response()
    response.status_code = 200
    response.reason = 'OK'
    response.url = 'https://example.invalid/new'
    response.request = request
    response.raw = io.BytesIO(b'')
    response.history = [first]
    return response


def run():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, out = root / 'src', root / 'out'
        src.mkdir()
        (src / 'conf.py').write_text("master_doc = 'index'\nsource_suffix = '.rst'\n", encoding='utf-8')
        (src / 'index.rst').write_text(
            'See ext-link_, local-link_ and file-link_.\n\n'
            '.. _ext-link: https://example.invalid/old\n'
            '.. _local-link: doesntexist\n'
            '.. _file-link: other.rst\n',
            encoding='utf-8')
        (src / 'other.rst').write_text(':orphan:\n\nOther\n=====\n\nTarget text.\n', encoding='utf-8')
        with patch.object(requests.sessions.Session, 'send', redirected):
            app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'linkcheck',
                         status=io.StringIO(), warning=io.StringIO(), freshenv=True)
            app.build()
        observe('build_status', app.statuscode)
        report = out / 'output.txt'
        observe('text_report', report.read_text(encoding='utf-8') if report.exists() else '')
        js = out / 'output.json'
        rows = [json.loads(l) for l in js.read_text(encoding='utf-8').splitlines()] if js.exists() else []
        by = {r['uri']: r['status'] for r in rows}
        observe('local_status', by.get('doesntexist'))
        observe('ext_status', by.get('https://example.invalid/old'))
        observe('file_status', by.get('other.rst'))


case('linkcheck', lambda: run())
