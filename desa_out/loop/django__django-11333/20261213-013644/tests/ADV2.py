from desa_obs import case, observe
import sys
import types
from django.conf import settings

settings.configure(DEBUG=True, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urls', INSTALLED_APPS=[], MIDDLEWARE=['django.middleware.locale.LocaleMiddleware'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()

from django.http import HttpResponse
from django.test import Client
from django.urls import path, reverse, set_urlconf, get_urlconf, get_resolver, clear_url_caches
from django.urls.resolvers import URLResolver
from django.conf.urls.i18n import is_language_prefix_patterns_used

def view(request):
    return HttpResponse(reverse('test'))

urlconf = types.ModuleType('repro_urls')
urlconf.urlpatterns = [path('test/', view, name='test')]
sys.modules['repro_urls'] = urlconf

def exercise():
    set_urlconf(None)
    clear_url_caches()
    is_language_prefix_patterns_used.cache_clear()
    built = []
    original = URLResolver.__init__

    def tracking(self, *a, **kw):
        original(self, *a, **kw)
        built.append(self.urlconf_name)

    URLResolver.__init__ = tracking
    try:
        observe('before_url', reverse('test'))
        response = Client().get('/test/')
        observe('status', response.status_code)
        observe('body', response.content.decode('utf-8'))
        observe('urlconf_after', get_urlconf())
        get_resolver(settings.ROOT_URLCONF)
        observe('root_resolvers_built', len([b for b in built if b == 'repro_urls']))
    finally:
        URLResolver.__init__ = original

case('locale_request_round_trip', lambda: exercise())
