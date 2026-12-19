from desa_obs import case, observe
import sys
import types
from django.conf import settings

settings.configure(SECRET_KEY='repro', ROOT_URLCONF='repro_urls', INSTALLED_APPS=[], MIDDLEWARE=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()

from django.http import HttpResponse
from django.urls import clear_url_caches, path, reverse

def view(request):
    return HttpResponse('ok')

urlconf = types.ModuleType('repro_urls')
urlconf.urlpatterns = [path('test/', view, name='test')]
sys.modules[urlconf.__name__] = urlconf

def exercise():
    reverse('test')
    reverse('test', urlconf=settings.ROOT_URLCONF)
    urlconf.urlpatterns = [path('new/', view, name='test')]
    clear_url_caches()
    observe('default_after_clear', reverse('test'))
    observe('explicit_after_clear', reverse('test', urlconf=settings.ROOT_URLCONF))

case('clear_warmed_caches', lambda: exercise())
