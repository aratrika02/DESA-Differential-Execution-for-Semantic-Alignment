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

pattern = r'entries/(?P<pk>[^/.]+)/relationships/(?P<related_field>\w+)'
case('display_path', lambda: simplify_regex(pattern))
