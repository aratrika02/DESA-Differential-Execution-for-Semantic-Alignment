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
from django.contrib.admin.views.autocomplete import AutocompleteJsonView
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import models
from django.test import RequestFactory

call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)

# The view needs only this source model's metadata, not a source table.
class Assignment(models.Model):
    owner = models.ForeignKey(User, to_field='username', limit_choices_to={'is_active': True}, on_delete=models.CASCADE)

    class Meta:
        app_label = 'auth'

class UserSearchAdmin(admin.ModelAdmin):
    search_fields = ('username',)

class NotesView(AutocompleteJsonView):
    def serialize_result(self, obj, to_field_name):
        return {**super().serialize_result(obj, to_field_name), 'notes': obj.first_name}

site = admin.AdminSite()
site.register(User, UserSearchAdmin)
site.register(Assignment)
jane = User.objects.create(pk=1, username='jane', first_name='Desk A', is_staff=True, is_superuser=True)
User.objects.create(pk=2, username='janet', first_name='Desk B', is_active=False)
User.objects.create(pk=3, username='mike', first_name='Desk C')

def run():
    request = RequestFactory().get('/', {
        'term': 'jan', 'app_label': Assignment._meta.app_label,
        'model_name': Assignment._meta.model_name, 'field_name': 'owner',
    })
    request.user = jane
    response = NotesView.as_view(admin_site=site)(request)
    return json.loads(response.content.decode('utf-8'))

case('custom_target_result', lambda: run())
