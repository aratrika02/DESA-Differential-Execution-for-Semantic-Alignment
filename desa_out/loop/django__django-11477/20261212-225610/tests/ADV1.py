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

from django.conf.urls.i18n import i18n_patterns
from django.http import HttpResponse
from django.urls import re_path, translate_url, reverse
from django.utils import translation


def view(request, *args, **kwargs):
    return HttpResponse('ok')


urls = types.ModuleType('repro_urls')
urls.urlpatterns = i18n_patterns(
    re_path(r'^pos/(\w+)/$', view, name='pos'),
    re_path(r'^opt/(?P<foo>\w+)?/?$', view, {'extra': 'e'}, name='opt'),
)
sys.modules['repro_urls'] = urls

with translation.override('en'):
    case('positional', lambda: translate_url('/en/pos/x/', 'nl'))
    case('reverse_args', lambda: reverse('pos', args=['x']))
    case('default_absent', lambda: translate_url('/en/opt/', 'nl'))
    case('default_present', lambda: translate_url('/en/opt/bar/', 'nl'))
    observe('language_after', translation.get_language())
