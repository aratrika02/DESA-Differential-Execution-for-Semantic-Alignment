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
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import RequestFactory

call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)
user = User.objects.create(pk=1, username='jane', is_staff=True, is_superuser=True)
serialized = []

class UserAdmin2(admin.ModelAdmin):
    search_fields = ('username',)

site = admin.AdminSite()
site.register(User, UserAdmin2)
empty_site = admin.AdminSite()

class CustomView(AutocompleteJsonView):
    def serialize_result(self, obj, to_field_name):
        serialized.append(str(obj))
        return {'id': str(getattr(obj, to_field_name)), 'text': str(obj), 'tag': 'x'}

def call(site_, field_name, term='jane'):
    params = {'term': term, 'app_label': LogEntry._meta.app_label, 'model_name': LogEntry._meta.model_name, 'field_name': field_name}
    request = RequestFactory().get('/', params)
    request.user = user
    return CustomView.as_view(admin_site=site_)(request)

case('custom_site_hook', lambda: json.loads(call(site, 'user').content))
serialized.clear()
case('non_relation_field', lambda: call(site, 'action_flag'))
case('unregistered_target', lambda: call(empty_site, 'user'))
observe('serialized_on_rejected', list(serialized))
