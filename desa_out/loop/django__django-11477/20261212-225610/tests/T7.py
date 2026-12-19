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
from django.urls import include, path, translate_url
from django.utils import translation


def view(request, item_id):
    return HttpResponse('ok')


items = [path('item/<int:item_id>/', view, name='item')]
urls = types.ModuleType('repro_urls')
urls.urlpatterns = i18n_patterns(
    path('account/', include((items, 'catalog'), namespace='account')),
)
sys.modules['repro_urls'] = urls

with translation.override('en'):
    case('translated_zero', lambda: translate_url('/en/account/item/0/', 'nl'))
