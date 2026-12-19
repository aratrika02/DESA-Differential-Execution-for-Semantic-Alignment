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
from django.urls import include, path, re_path, translate_url
from django.utils import translation


def view(request, *args, **kwargs):
    return HttpResponse('ok')


inner = [re_path(r'^opt/(?P<foo>\w+)?/?$', view, name='opt')]
urls = types.ModuleType('repro_urls')
urls.urlpatterns = i18n_patterns(
    path('cat/<int:cat>/', include((inner, 'app'), namespace='account')),
)
sys.modules['repro_urls'] = urls

with translation.override('en'):
    case('absent', lambda: translate_url('/en/cat/5/opt/', 'nl'))
    case('present', lambda: translate_url('/en/cat/5/opt/bar/', 'nl'))
    observe('language_after', translation.get_language())
