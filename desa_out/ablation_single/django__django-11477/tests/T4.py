from desa_obs import case, observe
import sys
import types

sys.dont_write_bytecode = True
from django.conf import settings

settings.configure(
    USE_I18N=True, LANGUAGE_CODE='en',
    LANGUAGES=[('en', 'English'), ('nl', 'Dutch')],
    ROOT_URLCONF='repro_urls', INSTALLED_APPS=[], ALLOWED_HOSTS=['testserver'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)

import django
django.setup()

from django.conf.urls.i18n import i18n_patterns
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import re_path
from django.utils import translation
from django.views.i18n import set_language


def view(request, **kwargs):
    return HttpResponse('ok')


urls_module = types.ModuleType('repro_urls')
urls_module.urlpatterns = i18n_patterns(
    re_path(r'^optional/(?P<foo>\w+)?/?$', view, name='optional'),
)
sys.modules['repro_urls'] = urls_module


def switch():
    request = RequestFactory().post('/setlang/', {'language': 'nl', 'next': '/en/optional/'})
    response = set_language(request)
    observe('status', response.status_code)
    cookie = response.cookies.get(settings.LANGUAGE_COOKIE_NAME)
    observe('language_cookie', cookie.value if cookie is not None else None)
    return response.get('Location')


with translation.override('en'):
    case('location', lambda: switch())
