from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True

import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
)
django.setup()

from django.contrib.admindocs.views import simplify_regex

case('mixed_trailing_named', lambda: simplify_regex(r'^(?P<a>\w+)/(\w+)/(?P<b>\w+)'))
case('unnamed_then_trailing_named', lambda: simplify_regex(r'^a/(\w+)/b/(?P<c>\w+)'))
case('two_unnamed_has_var', lambda: '<var>' in simplify_regex(r'^a/(\w+)/b/(\w+)$'))
