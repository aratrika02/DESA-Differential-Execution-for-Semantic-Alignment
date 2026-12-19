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
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.admin.views.autocomplete import AutocompleteJsonView
from django.contrib.auth.models import Permission, User
from django.core.management import call_command
from django.test import RequestFactory

call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)
User.objects.create(pk=1, username='jane')
no_access = User.objects.create(username='no_access', is_staff=True)
reader = User.objects.create(username='reader', is_staff=True)
editor = User.objects.create(username='editor', is_staff=True)
reader.user_permissions.add(Permission.objects.get(content_type__app_label='auth', codename='view_user'))
editor.user_permissions.add(Permission.objects.get(content_type__app_label='auth', codename='change_user'))

def run(actor):
    request = RequestFactory().get('/', {
        'term': 'jane', 'app_label': LogEntry._meta.app_label,
        'model_name': LogEntry._meta.model_name, 'field_name': 'user',
    })
    request.user = actor
    return AutocompleteJsonView.as_view(admin_site=admin.site)(request).status_code

case('no_permission', lambda: run(no_access))
case('view_permission', lambda: run(reader))
case('change_permission', lambda: run(editor))
