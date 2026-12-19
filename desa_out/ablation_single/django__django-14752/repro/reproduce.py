"""Reproduce: AutocompleteJsonView has no serialize_result() extension point.

The issue asks for a `serialize_result(obj, to_field_name)` hook on
AutocompleteJsonView so that subclasses can add extra fields to each result
without having to override the whole `get()` method.

The scenario below is exactly the customization proposed in the issue:

    class CustomAutocompleteJsonView(AutocompleteJsonView):
        def serialize_result(self, obj, to_field_name):
            return super().serialize_result(obj, to_field_name) | {'email': obj.email}

In this unpatched checkout AutocompleteJsonView has no serialize_result()
method, so the override is never called and the extra field never reaches the
JSON response.
"""
import json
import sys

sys.dont_write_bytecode = True

from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        },
    },
    INSTALLED_APPS=[
        'django.contrib.admin',
        'django.contrib.auth',
        'django.contrib.contenttypes',
        'django.contrib.sessions',
        'django.contrib.messages',
    ],
    MIDDLEWARE=[],
    TEMPLATES=[
        {
            'BACKEND': 'django.template.backends.django.DjangoTemplates',
            'DIRS': [],
            'APP_DIRS': True,
            'OPTIONS': {
                'context_processors': [
                    'django.template.context_processors.request',
                    'django.contrib.auth.context_processors.auth',
                    'django.contrib.messages.context_processors.messages',
                ],
            },
        },
    ],
    USE_TZ=True,
    DEFAULT_AUTO_FIELD='django.db.models.AutoField',
)

import django  # noqa: E402

django.setup()

from django.contrib import admin  # noqa: E402
from django.contrib.admin.models import LogEntry  # noqa: E402
from django.contrib.admin.views.autocomplete import AutocompleteJsonView  # noqa: E402
from django.contrib.auth.models import User  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.test import RequestFactory  # noqa: E402

call_command('migrate', run_syncdb=True, verbosity=0, interactive=False)

site = admin.site


class CustomAutocompleteJsonView(AutocompleteJsonView):
    """The customization the issue asks to be possible."""

    def serialize_result(self, obj, to_field_name):
        return super().serialize_result(obj, to_field_name) | {'email': obj.email}


user = User.objects.create_superuser(
    username='jane', password='secret', email='jane@example.com',
)

factory = RequestFactory()
# LogEntry.user is a ForeignKey to User; UserAdmin has search_fields, so this
# is a valid autocomplete source field.
request = factory.get('/', {
    'term': 'jane',
    'app_label': LogEntry._meta.app_label,
    'model_name': LogEntry._meta.model_name,
    'field_name': 'user',
})
request.user = user

print('AutocompleteJsonView has serialize_result:',
      hasattr(AutocompleteJsonView, 'serialize_result'))

response = CustomAutocompleteJsonView.as_view(admin_site=site)(request)
print('status code:', response.status_code)
data = json.loads(response.content.decode('utf-8'))
print('response data:', data)

results = data['results']
expected = {'id': str(user.pk), 'text': 'jane', 'email': 'jane@example.com'}
if results == [expected]:
    print('Custom serialize_result() was honoured: extra field present.')
    print('BUG_NOT_REPRODUCED')
else:
    print('Expected results:', [expected])
    print('Actual results:  ', results)
    print('The serialize_result() override was ignored: the extra "email" '
          'field is missing from the autocomplete response.')
    print('BUG_REPRODUCED')
