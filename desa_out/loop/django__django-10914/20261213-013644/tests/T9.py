from desa_obs import case, observe
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import django


def documents_old_default():
    root = Path(django.__file__).resolve().parent.parent
    text = (root / 'docs' / 'ref' / 'settings.txt').read_text(encoding='utf-8')
    section = text.partition('.. setting:: FILE_UPLOAD_PERMISSIONS')[2]
    section = section.split('\n.. setting:: ', 1)[0]
    return any(re.fullmatch(r'Default:\s*`*None`*\.?', line.strip()) for line in section.splitlines())


case('documents_none_as_default', lambda: documents_old_default())
