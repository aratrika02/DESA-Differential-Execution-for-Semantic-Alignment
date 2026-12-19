from desa_obs import case, observe
import tempfile
from pathlib import Path

from sphinx.application import Sphinx


def read_formats():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'src'
        header = 'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
        for directory, msgid, translation in (
            ('fig_locale', 'Fig. %s', 'Project figure %s'),
            ('code_locale', 'Listing %s', 'Project listing %s'),
        ):
            messages = src / directory / 'da' / 'LC_MESSAGES'
            messages.mkdir(parents=True)
            entry = 'msgid "{}"\nmsgstr "{}"\n'.format(msgid, translation)
            (messages / 'sphinx.po').write_text(header + entry, encoding='utf-8')
        (src / 'conf.py').write_text("master_doc = 'index'\nlanguage = 'da'\nlocale_dirs = ['fig_locale', 'code_locale']\ngettext_auto_build = True\nnumfig = True\n", encoding='utf-8')
        (src / 'index.rst').write_text('Test\n====\n', encoding='utf-8')
        app = Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'html', status=None, warning=None)
        return {key: app.config.numfig_format[key] for key in ('figure', 'code-block')}


case('project_formats', lambda: read_formats())