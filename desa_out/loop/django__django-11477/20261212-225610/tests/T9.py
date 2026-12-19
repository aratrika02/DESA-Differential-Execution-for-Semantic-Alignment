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
from django.urls import re_path, resolve
from django.utils import translation


def view(request, foo=None):
    return HttpResponse('missing' if foo is None else foo)


urls = types.ModuleType('repro_urls')
urls.urlpatterns = i18n_patterns(
    re_path(r'^optional/(?P<foo>\w+)?/?$', view, name='optional'),
)
sys.modules['repro_urls'] = urls


def view_body(path):
    match = resolve(path)
    return match.func(None, *match.args, **match.kwargs).content.decode('utf-8')


with translation.override('en'):
    case('view_without_capture', lambda: view_body('/en/optional/'))
    case('view_with_capture', lambda: view_body('/en/optional/bar/'))
