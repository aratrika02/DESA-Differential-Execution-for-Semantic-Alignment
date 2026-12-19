from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True

from django.conf import settings
settings.configure(
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages'],
    MIDDLEWARE=[], USE_TZ=True, DEFAULT_AUTO_FIELD='django.db.models.AutoField',
)
import django
django.setup()
from django.contrib.admin.views.autocomplete import AutocompleteJsonView
from django.contrib.auth.models import User

obj = User(pk=17, username='jane')
case('serialize_id', lambda: AutocompleteJsonView().serialize_result(obj, 'id'))
case('serialize_username', lambda: AutocompleteJsonView().serialize_result(obj, 'username'))
