from desa_obs import case, observe
import sys
import types
from urllib.parse import urlsplit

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
from django.urls import re_path, translate_url
from django.utils import translation


def view(request):
    return HttpResponse('ok')


urls = types.ModuleType('repro_urls')
urls.urlpatterns = i18n_patterns(
    re_path(r'^optional/(?P<foo>\w+)?/?$', view, name='optional'),
)
sys.modules['repro_urls'] = urls


def translate_absolute(url):
    parts = urlsplit(translate_url(url, 'nl'))
    observe('other_parts', [parts.scheme, parts.netloc, parts.query, parts.fragment])
    return parts.path


with translation.override('en'):
    case('absolute_path', lambda: translate_absolute('https://example.test:8443/en/optional/?page=2&sort=asc#results'))
