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
from django.urls import include, path, re_path, translate_url
from django.utils import translation


def view(request, pk, edition=None):
    return HttpResponse('ok')


urls_module = types.ModuleType('repro_urls')
urls_module.urlpatterns = i18n_patterns(
    re_path(r'^catalog/(?:edition-(?P<edition>\w+)/)?', include([
        path('item/<int:pk>/', view, name='item'),
    ])),
)
sys.modules['repro_urls'] = urls_module

with translation.override('en'):
    case('mixed_route', lambda: translate_url('/en/catalog/item/0/', 'nl'))
