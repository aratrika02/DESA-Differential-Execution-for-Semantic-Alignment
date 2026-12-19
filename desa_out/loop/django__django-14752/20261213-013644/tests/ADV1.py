from desa_obs import case, observe
import json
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
from django.contrib.auth.models import User, Group
from django.core.management import call_command
from django.test import RequestFactory

call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)
user = User.objects.create(pk=1, username='jane', email='jane@example.com', is_staff=True, is_superuser=True)
Group.objects.create(pk=5, name='staff')
serialized = []

class CustomView(AutocompleteJsonView):
    def serialize_result(self, obj, to_field_name):
        serialized.append(str(obj))
        return {'id': str(getattr(obj, to_field_name)), 'text': str(obj), 'kind': 'group'}

nosearch_site = admin.AdminSite()
nosearch_site.register(User)

def call(view, site, params):
    request = RequestFactory().get('/', params)
    request.user = user
    return view.as_view(admin_site=site)(request)

def m2m():
    params = {'term': 'sta', 'app_label': 'auth', 'model_name': 'user', 'field_name': 'groups'}
    return json.loads(call(CustomView, admin.site, params).content)

case('m2m_custom', m2m)
case('missing_param', lambda: call(CustomView, admin.site, {'term': '', 'app_label': 'auth', 'model_name': 'user'}))
case('unknown_model', lambda: call(CustomView, admin.site, {'term': '', 'app_label': 'auth', 'model_name': 'nope', 'field_name': 'groups'}))
case('unknown_field', lambda: call(CustomView, admin.site, {'term': '', 'app_label': 'auth', 'model_name': 'user', 'field_name': 'nope'}))
case('no_search_fields', lambda: call(CustomView, nosearch_site, {'term': '', 'app_label': LogEntry._meta.app_label, 'model_name': LogEntry._meta.model_name, 'field_name': 'user'}))
observe('serialized_on_rejected', [s for s in serialized if s != 'staff'])
