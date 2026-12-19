from desa_obs import case, observe
import sys
import types
from django.conf import settings

settings.configure(DEBUG=True, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urls', INSTALLED_APPS=[], MIDDLEWARE=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
import django
django.setup()

from django.http import HttpResponse
from django.test import Client
from django.urls import path, reverse, set_urlconf
from django.urls.resolvers import URLResolver

def view(request):
    return HttpResponse(reverse('test'))

urlconf = types.ModuleType('repro_urls')
urlconf.urlpatterns = [path('test/', view, name='test')]
sys.modules[urlconf.__name__] = urlconf

def exercise():
    set_urlconf(None)
    populated = []
    original = URLResolver._populate

    def track(self):
        if not any(resolver is self for resolver in populated):
            populated.append(self)
        return original(self)

    URLResolver._populate = track
    try:
        observe('before_request_url', reverse('test'))
        response = Client().get('/test/')
        observe('response_status', response.status_code)
        observe('in_request_url', response.content.decode('utf-8'))
        observe('populated_resolver_count', len(populated))
    finally:
        URLResolver._populate = original

case('request_round_trip', lambda: exercise())
