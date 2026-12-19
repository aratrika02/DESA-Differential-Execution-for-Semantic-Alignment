from desa_obs import case, observe
import sys
import types

sys.dont_write_bytecode = True
from django.conf import settings

settings.configure(
    USE_I18N=True, LANGUAGE_CODE='en',
    LANGUAGES=[('en', 'English'), ('nl', 'Dutch')],
    ROOT_URLCONF='repro_urls', INSTALLED_APPS=[],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)

import django
django.setup()

from django.http import HttpResponse
from django.urls import re_path, reverse


def view(request, **kwargs):
    return HttpResponse('ok')


urls_module = types.ModuleType('repro_urls')
urls_module.urlpatterns = [
    re_path(r'^optional/(?P<arg1>\d+)/(?:(?P<arg2>\d+)/)?', view, name='named_optional'),
]
sys.modules['repro_urls'] = urls_module

case('omitted_kwarg', lambda: reverse('named_optional', kwargs={'arg1': 1}))
case('supplied_kwarg', lambda: reverse('named_optional', kwargs={'arg1': 1, 'arg2': 2}))
case('omitted_positional', lambda: reverse('named_optional', args=[1]))
case('supplied_positional', lambda: reverse('named_optional', args=[1, 2]))
