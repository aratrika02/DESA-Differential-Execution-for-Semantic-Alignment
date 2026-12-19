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

from django.conf.urls.i18n import i18n_patterns
from django.http import HttpResponse
from django.urls import path, translate_url
from django.utils import translation


def view(request):
    return HttpResponse('ok')


urls_module = types.ModuleType('repro_urls')
urls_module.urlpatterns = i18n_patterns(
    path('unnamed/', view),
    path('users/', view, name='users'),
)
sys.modules['repro_urls'] = urls_module

with translation.override('en'):
    case('unresolved', lambda: translate_url('/en/nonexistent/', 'nl'))
    case('unreversible', lambda: translate_url('/en/unnamed/?q=1#part', 'nl'))
    observe('after_failure', translation.get_language())

with translation.override('nl'):
    case('ordinary_path', lambda: translate_url('/nl/users/', 'en'))
    observe('after_success', translation.get_language())
