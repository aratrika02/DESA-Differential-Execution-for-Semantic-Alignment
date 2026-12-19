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

from django.contrib.admindocs.views import simplify_regex

case('named_groups_with_literal_suffix', lambda: simplify_regex(r'^(?P<a>(x|y)(\(|\)))/b/(?P<c>\w+)ab'))
case('escaped_parentheses_around_capture', lambda: simplify_regex(r'^a/\((\w+)\)$'))
