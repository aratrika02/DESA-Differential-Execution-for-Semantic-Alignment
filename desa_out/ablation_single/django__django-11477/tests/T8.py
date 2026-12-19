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
from django.urls import re_path, resolve
from django.utils import translation


def view(request, foo):
    return HttpResponse('ok')


urls_module = types.ModuleType('repro_urls')
urls_module.urlpatterns = i18n_patterns(
    re_path(r'^optional/(?P<foo>\w+)?/?$', view, name='optional'),
)
sys.modules['repro_urls'] = urls_module


def resolved_kwargs():
    match = resolve('/en/optional/')
    observe('resolved_args', list(match.args))
    return dict(match.kwargs)


with translation.override('en'):
    case('resolved_kwargs', lambda: resolved_kwargs())
