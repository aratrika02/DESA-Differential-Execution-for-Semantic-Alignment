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
from django.contrib.admin.views.autocomplete import AutocompleteJsonView
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import models
from django.test import RequestFactory

call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)

class UserReference(models.Model):
    account = models.ForeignKey(User, to_field='username', on_delete=models.CASCADE)
    class Meta:
        app_label = 'admin'

admin.site.register(UserReference)
user = User.objects.create(pk=17, username='jane', email='jane@example.com', is_staff=True, is_superuser=True)

class CustomView(AutocompleteJsonView):
    def serialize_result(self, obj, to_field_name):
        return super().serialize_result(obj, to_field_name) | {'target_field': to_field_name, 'email': obj.email}

def lookup():
    request = RequestFactory().get('/', {'term': 'jane', 'app_label': UserReference._meta.app_label, 'model_name': UserReference._meta.model_name, 'field_name': 'account'})
    request.user = user
    return json.loads(CustomView.as_view(admin_site=admin.site)(request).content)

case('custom_alternate_field', lambda: lookup())
