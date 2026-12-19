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
requester = User.objects.create(pk=1, username='amy', is_staff=True, is_superuser=True)
User.objects.bulk_create([User(pk=2, username='zoe'), User(pk=3, username='mira')])

class RelatedAdmin(admin.ModelAdmin):
    search_fields = ('username',)
    ordering = ('-username',)

    def get_paginator(self, request, queryset, per_page, *args, **kwargs):
        return super().get_paginator(request, queryset, 2, *args, **kwargs)

site = admin.AdminSite()
site.register(User, RelatedAdmin)
serialized = []

class CustomView(AutocompleteJsonView):
    def serialize_result(self, obj, to_field_name):
        serialized.append(obj.username)
        return {'id': str(getattr(obj, to_field_name)), 'text': obj.username.upper(), 'length': len(obj.username)}

def lookup(page):
    serialized.clear()
    request = RequestFactory().get('/', {'term': '', 'page': str(page), 'app_label': LogEntry._meta.app_label, 'model_name': LogEntry._meta.model_name, 'field_name': 'user'})
    request.user = requester
    data = json.loads(CustomView.as_view(admin_site=site)(request).content)
    observe(f'more_{page}', data['pagination']['more'])
    observe(f'serialized_page_{page}', sorted(serialized))
    return data['results']

case('page_one', lambda: lookup(1))
case('page_two', lambda: lookup(2))
