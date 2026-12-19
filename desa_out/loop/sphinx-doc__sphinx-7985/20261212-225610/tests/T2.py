from desa_obs import case, observe
import io
import json
import tempfile
from pathlib import Path

from sphinx.application import Sphinx


def run():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src, out = root / 'src', root / 'out'
        src.mkdir()
        (src / 'conf.py').write_text("master_doc = 'index'\nsource_suffix = '.rst'\n", encoding='utf-8')
        (src / 'index.rst').write_text('broken local-link_\n\n.. _local-link: doesntexist\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(out), str(root / 'doctrees'), 'linkcheck', status=io.StringIO(), warning=io.StringIO(), freshenv=True)
        app.build()
        observe('build_status', app.statuscode)
        report = out / 'output.json'
        rows = [json.loads(line) for line in report.read_text(encoding='utf-8').splitlines()] if report.exists() else []
        local = [row for row in rows if row.get('uri') == 'doesntexist']
        observe('local_json_statuses', sorted(row['status'] for row in local if 'status' in row))
        fields = {'filename', 'lineno', 'status', 'code', 'uri', 'info'}
        observe('has_standard_fields', any(fields.issubset(row) for row in local))


case('linkcheck', lambda: run())
