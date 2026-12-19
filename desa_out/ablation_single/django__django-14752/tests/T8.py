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
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.http import JsonResponse
from django.test import RequestFactory

call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)
user = User.objects.create(pk=1, username='jane', email='jane@example.com', is_staff=True, is_superuser=True)

class LegacyEmailView(AutocompleteJsonView):
    def get(self, request, *args, **kwargs):
        self.term, self.model_admin, self.source_field, to_field_name = self.process_request(request)
        if not self.has_perm(request):
            raise PermissionDenied
        self.object_list = self.get_queryset()
        context = self.get_context_data()
        return JsonResponse({
            'results': [
                {'id': str(getattr(obj, to_field_name)), 'text': str(obj), 'email': obj.email}
                for obj in context['object_list']
            ],
            'pagination': {'more': context['page_obj'].has_next()},
        })

def run():
    request = RequestFactory().get('/', {
        'term': 'jane', 'app_label': LogEntry._meta.app_label,
        'model_name': LogEntry._meta.model_name, 'field_name': 'user',
    })
    request.user = user
    response = LegacyEmailView.as_view(admin_site=admin.site)(request)
    return {'status': response.status_code, 'data': json.loads(response.content.decode('utf-8'))}

case('legacy_response', lambda: run())
