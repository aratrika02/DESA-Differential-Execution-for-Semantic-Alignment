from desa_obs import case, observe
import tempfile
from pathlib import Path

from sphinx import locale
from sphinx.util.i18n import CatalogInfo

HEADER = 'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
FIRST = 'msgid "Hello world"\nmsgstr "HELLO WORLD"\n'
SECOND = 'msgid "Hello world"\nmsgstr "SECOND HELLO WORLD"\n\nmsgid "Hello sphinx"\nmsgstr "HELLO SPHINX"\n'

def run():
    with tempfile.TemporaryDirectory() as tmp:
        for directory, entries in [('first', FIRST), ('second', SECOND)]:
            base = Path(tmp) / directory
            messages = base / 'en' / 'LC_MESSAGES'
            messages.mkdir(parents=True)
            (messages / 'myext.po').write_text(HEADER + entries, encoding='utf-8')
            CatalogInfo(str(messages), 'myext', 'utf-8').write_mo('en')
            locale.init([str(base)], 'en', 'myext')
        translate = locale.get_translation('myext')
        observe('overlapping_message', translate('Hello world'))
        observe('new_message', translate('Hello sphinx'))
        observe('missing_message', translate('Hello reST'))

case('merge_extension_catalogs', lambda: run())