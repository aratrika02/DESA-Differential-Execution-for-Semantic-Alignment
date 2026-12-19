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
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import models
from django.test import RequestFactory

call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)

class StaffReference(models.Model):
    account = models.ForeignKey(User, to_field='username', limit_choices_to={'is_staff': True}, on_delete=models.CASCADE)
    class Meta:
        app_label = 'admin'

admin.site.register(StaffReference)
user = User.objects.create(pk=17, username='team-jane', is_staff=True, is_superuser=True)
User.objects.create(pk=18, username='team-alex', is_staff=False)

def lookup():
    request = RequestFactory().get('/', {'term': 'team', 'app_label': StaffReference._meta.app_label, 'model_name': StaffReference._meta.model_name, 'field_name': 'account'})
    request.user = user
    return json.loads(admin.site.autocomplete_view(request).content)

case('restricted_lookup', lambda: lookup())
