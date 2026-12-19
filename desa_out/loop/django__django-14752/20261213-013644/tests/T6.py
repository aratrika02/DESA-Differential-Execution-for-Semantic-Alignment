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
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.admin.views.autocomplete import AutocompleteJsonView
from django.contrib.auth.models import Permission, User
from django.core.management import call_command
from django.test import RequestFactory

call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)
actor = User.objects.create(username='editor', is_staff=True)
User.objects.create(username='jane')
serialized = []

class CustomView(AutocompleteJsonView):
    def serialize_result(self, obj, to_field_name):
        serialized.append(obj.username)
        return super().serialize_result(obj, to_field_name)

def lookup(permission):
    if permission:
        grant = Permission.objects.get(content_type__app_label='auth', content_type__model='user', codename=f'{permission}_user')
        actor.user_permissions.set([grant])
    request = RequestFactory().get('/', {'term': 'jane', 'app_label': LogEntry._meta.app_label, 'model_name': LogEntry._meta.model_name, 'field_name': 'user'})
    request.user = User.objects.get(pk=actor.pk)
    return CustomView.as_view(admin_site=admin.site)(request).status_code

case('no_permission', lambda: lookup(None))
observe('serialized_when_denied', list(serialized))
case('view_permission', lambda: lookup('view'))
case('change_permission', lambda: lookup('change'))
