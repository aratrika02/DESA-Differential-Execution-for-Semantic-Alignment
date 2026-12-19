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

from django.contrib.admindocs.utils import replace_named_groups

case('nested_named_group', lambda: replace_named_groups(r'^(?P<a>(x|y))'))
