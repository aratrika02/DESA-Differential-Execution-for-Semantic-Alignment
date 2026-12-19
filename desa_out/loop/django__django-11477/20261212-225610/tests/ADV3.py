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
from django.urls import path, re_path, translate_url, register_converter
from django.utils import translation


class Num:
    regex = '[a-z0-9]+'

    def to_python(self, value):
        if not value.isdigit():
            raise ValueError(value)
        return int(value)

    def to_url(self, value):
        return str(value)


register_converter(Num, 'num')


def view(request, *args, **kwargs):
    return HttpResponse('ok')


urls = types.ModuleType('repro_urls')
urls.urlpatterns = i18n_patterns(
    path('item/<num:n>/', view, name='item_num'),
    re_path(r'^item/(?P<foo>\w+)/(?:(?P<bar>\w+)/)?$', view, name='item'),
    re_path(r'^ab/(?P<x>a|b)/$', view, name='ab'),
)
sys.modules['repro_urls'] = urls

with translation.override('en'):
    case('absent', lambda: translate_url('/en/item/abc/', 'nl'))
    case('present', lambda: translate_url('/en/item/abc/xyz/', 'nl'))
    case('converter_ok', lambda: translate_url('/en/item/12/', 'nl'))
    case('unreversible', lambda: translate_url('/en/ab/a/', 'nl'))
    observe('language_after', translation.get_language())
