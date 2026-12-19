from desa_obs import case, observe
import sys
import types
from django.conf import settings

settings.configure(SECRET_KEY='repro', ROOT_URLCONF='repro_urls', INSTALLED_APPS=[], MIDDLEWARE=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()

from django.http import HttpResponse
from django.urls import path, resolve, reverse, set_urlconf

def view(request):
    return HttpResponse('ok')

for module_name, name in [('repro_urls', 'test'), ('repro_other_urls', 'other')]:
    urlconf = types.ModuleType(module_name)
    urlconf.urlpatterns = [path(name + '/', view, name=name)]
    sys.modules[module_name] = urlconf

def exercise():
    set_urlconf('repro_other_urls')
    try:
        observe('override_reverse', reverse('other'))
        observe('override_resolve', resolve('/other/').url_name)
        observe('explicit_root_reverse', reverse('test', urlconf=settings.ROOT_URLCONF))
    finally:
        set_urlconf(None)
    observe('reset_reverse', reverse('test'))

case('override_and_reset', lambda: exercise())
