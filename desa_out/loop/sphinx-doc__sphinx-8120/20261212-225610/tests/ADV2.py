from desa_obs import case, observe
import tempfile
from pathlib import Path

from sphinx.application import Sphinx
from sphinx.locale import get_translation

HEADER = 'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'

def make(root, lang, with_po):
    src = root / 'src'
    messages = src / 'locale' / (lang or 'da') / 'LC_MESSAGES'
    messages.mkdir(parents=True)
    conf = "master_doc = 'index'\nlocale_dirs = ['locale']\ngettext_auto_build = True\n"
    if lang:
        conf += "language = '%s'\n" % lang
    (src / 'conf.py').write_text(conf, encoding='utf-8')
    (src / 'index.rst').write_text('Test\n====\n', encoding='utf-8')
    if with_po:
        (messages / 'sphinx.po').write_text(HEADER + 'msgid "Fig. %s"\nmsgstr "Foobar %s"\n', encoding='utf-8')
    Sphinx(str(src), str(src), str(root / 'out'), str(root / 'doctrees'), 'html', status=None, warning=None)

def none_lang():
    with tempfile.TemporaryDirectory() as tmp:
        make(Path(tmp), None, False)
        observe('none_lang_fig', get_translation('sphinx')('Fig. %s'))

def unknown_lang():
    with tempfile.TemporaryDirectory() as tmp:
        make(Path(tmp), 'xx', False)
        observe('unknown_lang_fig', get_translation('sphinx')('Fig. %s'))

def da_lang():
    with tempfile.TemporaryDirectory() as tmp:
        make(Path(tmp), 'da', True)
        t = get_translation('sphinx')
        observe('da_fig', t('Fig. %s'))
        observe('da_listing', t('Listing %s'))

case('language_none', none_lang)
case('language_unknown', unknown_lang)
case('language_da_override', da_lang)
