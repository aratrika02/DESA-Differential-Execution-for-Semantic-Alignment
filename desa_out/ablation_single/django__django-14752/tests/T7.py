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
from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import RequestFactory

call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)

class GroupSearchAdmin(admin.ModelAdmin):
    search_fields = ('groups__name', 'username')
    ordering = ('username',)

site = admin.AdminSite()
site.register(User, GroupSearchAdmin)
jane = User.objects.create(pk=1, username='jane')
actor = User.objects.create(pk=2, username='team-admin', is_staff=True, is_superuser=True)
User.objects.create(pk=3, username='other')
for name in ('team-east', 'team-west'):
    jane.groups.add(Group.objects.create(name=name))

def run():
    request = RequestFactory().get('/', {
        'term': 'team', 'app_label': LogEntry._meta.app_label,
        'model_name': LogEntry._meta.model_name, 'field_name': 'user',
    })
    request.user = actor
    response = site.autocomplete_view(request)
    return json.loads(response.content.decode('utf-8'))

case('relation_search', lambda: run())
