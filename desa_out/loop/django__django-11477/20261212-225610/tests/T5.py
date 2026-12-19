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
    ALLOWED_HOSTS=['*'],
)
import django
django.setup()

from django.http import HttpResponse
from django.urls import re_path, reverse
from django.utils import translation


def view(request):
    return HttpResponse('ok')


urls = types.ModuleType('repro_urls')
urls.urlpatterns = [
    re_path(r'^optional/(?P<arg1>\d+)/(?:(?P<arg2>\d+)/)?$', view, name='named_optional'),
]
sys.modules['repro_urls'] = urls

with translation.override('en'):
    case('without_optional_kwarg', lambda: reverse('named_optional', kwargs={'arg1': 1}))
    case('with_optional_kwarg', lambda: reverse('named_optional', kwargs={'arg1': 1, 'arg2': 2}))
