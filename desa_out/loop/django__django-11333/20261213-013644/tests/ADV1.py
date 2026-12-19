from desa_obs import case, observe
import sys
import types
from django.conf import settings

settings.configure(SECRET_KEY='repro', ROOT_URLCONF='repro_urls', INSTALLED_APPS=[], MIDDLEWARE=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()

from django.http import HttpResponse
from django.urls import path, resolve, set_urlconf, clear_url_caches
from django.urls.resolvers import URLResolver
from django.core.checks.urls import check_url_config
from django.conf.urls.i18n import is_language_prefix_patterns_used

def view(request):
    return HttpResponse('ok')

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
        observe('resolved_name', resolve('/test/').url_name)
        resolve('/test/', urlconf=settings.ROOT_URLCONF)
        observe('check_errors', len(check_url_config(None)))
        observe('lang_prefix', list(is_language_prefix_patterns_used(settings.ROOT_URLCONF)))
        observe('resolver_instances_built', len([b for b in built if b == 'repro_urls']))
    finally:
        URLResolver.__init__ = original

case('root_lookup_forms', lambda: exercise())
