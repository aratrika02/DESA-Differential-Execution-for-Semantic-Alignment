from desa_obs import case, observe
import sys

sys.dont_write_bytecode = True
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages'],
    MIDDLEWARE=[], USE_TZ=True, DEFAULT_AUTO_FIELD='django.db.models.AutoField',
)
import django

django.setup()
from django.contrib.admin.views.autocomplete import AutocompleteJsonView
from django.contrib.auth.models import User

user = User(id=42, username='jane')
case('serialize_pk', lambda: AutocompleteJsonView().serialize_result(user, 'id'))
case('serialize_username', lambda: AutocompleteJsonView().serialize_result(user, 'username'))
