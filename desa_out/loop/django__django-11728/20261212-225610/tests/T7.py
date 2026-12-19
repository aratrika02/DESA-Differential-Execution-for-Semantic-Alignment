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

case('anchored_named', lambda: simplify_regex(r'^(?P<a>\w+)/b/(?P<c>\w+)$'))
case('anchored_unnamed', lambda: simplify_regex(r'^(?P<a>\w+)/b/(\w+)$'))
case('anchored_nested_unnamed', lambda: simplify_regex(r'^(?P<a>\w+)/b/((x|y)\w+)$'))
