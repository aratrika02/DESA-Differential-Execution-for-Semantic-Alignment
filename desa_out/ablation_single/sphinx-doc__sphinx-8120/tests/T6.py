from desa_obs import case, observe
import tempfile
from pathlib import Path

from sphinx import locale
from sphinx.util.i18n import CatalogInfo


def lookups():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        domain = 'test_merge_extension'
        header = 'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
        for directory, entries in (
            ('first', [('Hello world', 'HELLO WORLD')]),
            ('second', [('Hello world', 'Second world'), ('Hello sphinx', 'HELLO SPHINX')]),
        ):
            messages = root / directory / 'en' / 'LC_MESSAGES'
            messages.mkdir(parents=True)
            po = header + '\n'.join('msgid "{}"\nmsgstr "{}"\n'.format(key, value) for key, value in entries)
            (messages / (domain + '.po')).write_text(po, encoding='utf-8')
            CatalogInfo(str(messages), domain, 'utf-8').write_mo('en')

        def read():
            translate = locale.get_translation(domain)
            return [translate(msg) for msg in ('Hello world', 'Hello sphinx', 'Hello reST')]

        observe('initial', read())
        locale.init([str(root / 'first')], 'en', domain)
        observe('after_first', read())
        locale.init([str(root / 'second')], 'en', domain, 'test_other_namespace')
        observe('after_other_namespace', read())
        locale.init([str(root / 'second')], 'en', domain)
        return read()


case('after_merge', lambda: lookups())