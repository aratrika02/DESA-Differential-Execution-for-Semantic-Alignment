"""Reproduction for the reported issue:

    "Multiple URLResolvers may be unintentionally be constructed by calls to
     django.urls.resolvers.get_resolver"

``get_resolver`` is memoized with ``functools.lru_cache`` on its ``urlconf``
argument.  Before a request is handled ``get_urlconf()`` is ``None``, so
``reverse()`` calls ``get_resolver(None)``; during request handling
``BaseHandler.get_response()`` calls ``set_urlconf(settings.ROOT_URLCONF)``, so
``reverse()``/``_get_response()`` then call ``get_resolver()`` /
``get_resolver('repro_urls')`` -- different cache keys for the same URLconf.
Each distinct URLResolver runs the expensive ``URLResolver._populate()`` again.
"""
import sys
import types

from django.conf import settings

settings.configure(
    DEBUG=True,
    SECRET_KEY='repro',
    ALLOWED_HOSTS=['*'],
    ROOT_URLCONF='repro_urls',
    INSTALLED_APPS=[],
    MIDDLEWARE=[],
    DATABASES={},
    USE_TZ=True,
)

import django  # noqa: E402

django.setup()

from django.http import HttpResponse  # noqa: E402
from django.urls import path, reverse  # noqa: E402
from django.urls.resolvers import URLResolver  # noqa: E402

# --- instrumentation: record every top-level URLResolver built and populated ---
built_resolvers = []
populate_calls = []

original_init = URLResolver.__init__
original_populate = URLResolver._populate


def counting_init(self, *args, **kwargs):
    original_init(self, *args, **kwargs)
    if self.__class__ is URLResolver:
        built_resolvers.append(self)


def counting_populate(self):
    if self.__class__ is URLResolver:
        populate_calls.append(self.urlconf_name)
        print('URLResolver._populate() ran for urlconf_name=%r' % (self.urlconf_name,))
    return original_populate(self)


URLResolver.__init__ = counting_init
URLResolver._populate = counting_populate


def view(request):
    # Inside request handling get_urlconf() is settings.ROOT_URLCONF.
    print('inside view: get_urlconf() ->', repr(get_urlconf()))
    print('inside view: reverse("test") ->', reverse('test'))
    return HttpResponse('ok')


urlconf = types.ModuleType('repro_urls')
urlconf.urlpatterns = [path('test/', view, name='test')]
sys.modules['repro_urls'] = urlconf

from django.test import Client  # noqa: E402
from django.urls import get_resolver, get_urlconf, set_urlconf  # noqa: E402

# Start from a clean state, as in a fresh process before any request is handled.
set_urlconf(None)
get_resolver.cache_clear()

print('get_urlconf() before any request ->', repr(get_urlconf()))
print('reverse("test") before any request ->', reverse('test'))
resolver_before = get_resolver()
print('resolver built before request: urlconf_name=%r' % (resolver_before.urlconf_name,))
print('get_resolver.cache_info() ->', get_resolver.cache_info())

response = Client().get('/test/')
print('response status code ->', response.status_code)
print('get_urlconf() after the request finished ->', repr(get_urlconf()))

resolver_after = get_resolver(settings.ROOT_URLCONF)
info = get_resolver.cache_info()
print('get_resolver.cache_info() ->', info)
print('resolver after request: urlconf_name=%r' % (resolver_after.urlconf_name,))
print('same URLResolver instance before/after request? ->', resolver_before is resolver_after)
print('URLResolver instances constructed ->', len(built_resolvers))
print('  their urlconf_names ->', [r.urlconf_name for r in built_resolvers])
print('URLResolver._populate() calls, by urlconf_name ->', populate_calls)

duplicate_populate = populate_calls.count(settings.ROOT_URLCONF) > 1
if resolver_before is not resolver_after and duplicate_populate:
    print('BUG: get_resolver returned two different URLResolver objects for the same '
          'URLconf %r (%r before the request, %r after it) and URLResolver._populate '
          'ran %d times for it (get_resolver cache: %s).'
          % (settings.ROOT_URLCONF, resolver_before.urlconf_name,
             resolver_after.urlconf_name,
             populate_calls.count(settings.ROOT_URLCONF), info))
    print('BUG_REPRODUCED')
else:
    print('Only one URLResolver was built and populated for %r.' % (settings.ROOT_URLCONF,))
    print('BUG_NOT_REPRODUCED')
