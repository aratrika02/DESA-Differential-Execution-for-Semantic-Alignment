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
actor = User.objects.create(pk=1, username='zoe', is_staff=True, is_superuser=True)
User.objects.create(pk=2, username='amy')
User.objects.create(pk=3, username='mo')
seen = []

class PagedUserAdmin(admin.ModelAdmin):
    search_fields = ('username',)
    ordering = ('username',)

    def get_paginator(self, request, queryset, per_page, *args, **kwargs):
        return super().get_paginator(request, queryset, 2, *args, **kwargs)

class LabelView(AutocompleteJsonView):
    def serialize_result(self, obj, to_field_name):
        seen.append(obj.username)
        return {'id': str(getattr(obj, to_field_name)), 'text': obj.username.upper(), 'extra': {'name': obj.username}}

site = admin.AdminSite()
site.register(User, PagedUserAdmin)

def run(page):
    seen.clear()
    request = RequestFactory().get('/', {
        'term': '', 'page': page, 'app_label': LogEntry._meta.app_label,
        'model_name': LogEntry._meta.model_name, 'field_name': 'user',
    })
    request.user = actor
    response = LabelView.as_view(admin_site=site)(request)
    observe('serialized_' + page, sorted(seen))
    return json.loads(response.content.decode('utf-8'))

case('page_1', lambda: run('1'))
case('page_2', lambda: run('2'))
