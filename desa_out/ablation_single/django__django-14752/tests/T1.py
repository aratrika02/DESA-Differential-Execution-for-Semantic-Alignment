from desa_obs import case, observe
import json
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
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import RequestFactory

call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)
user = User.objects.create(pk=1, username='jane', email='jane@example.com', is_staff=True, is_superuser=True)

class CustomAutocompleteJsonView(AutocompleteJsonView):
    def serialize_result(self, obj, to_field_name):
        return {**super().serialize_result(obj, to_field_name), 'email': obj.email}

def run():
    request = RequestFactory().get('/', {
        'term': 'jane', 'app_label': LogEntry._meta.app_label,
        'model_name': LogEntry._meta.model_name, 'field_name': 'user',
    })
    request.user = user
    response = CustomAutocompleteJsonView.as_view(admin_site=admin.site)(request)
    observe('status', response.status_code)
    return json.loads(response.content.decode('utf-8'))

case('response_data', lambda: run())
