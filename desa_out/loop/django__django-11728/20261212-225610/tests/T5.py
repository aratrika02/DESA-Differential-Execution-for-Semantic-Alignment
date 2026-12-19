from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True

import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
)
django.setup()

from django.contrib.admindocs.utils import replace_unnamed_groups

case('terminal_unnamed_group', lambda: replace_unnamed_groups(r'^a/(\w+)'))
case('nested_terminal_unnamed_group', lambda: replace_unnamed_groups(r'^a/((x|y)\w+)'))
