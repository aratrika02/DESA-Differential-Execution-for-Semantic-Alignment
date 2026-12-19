from desa_obs import case, observe
import sys
import types
from django.conf import settings

settings.configure(SECRET_KEY='repro', ROOT_URLCONF='repro_urls', INSTALLED_APPS=[], MIDDLEWARE=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()

from django.http import HttpResponse
from django.test import override_settings
from django.urls import get_resolver, path, reverse, set_urlconf

def view(request):
    return HttpResponse('ok')

for module_name, name in [('repro_urls', 'test'), ('repro_other_urls', 'other')]:
    urlconf = types.ModuleType(module_name)
    urlconf.urlpatterns = [path(name + '/', view, name=name)]
    sys.modules[module_name] = urlconf

def exercise():
    reverse('test')
    get_resolver().resolve('/test/')
    set_urlconf(settings.ROOT_URLCONF)
    try:
        with override_settings(ROOT_URLCONF='repro_other_urls'):
            observe('temporary_default', reverse('other'))
            observe('temporary_no_arg', get_resolver().resolve('/other/').url_name)
        observe('restored_default', reverse('test'))
    finally:
        set_urlconf(None)

case('change_root_urlconf', lambda: exercise())
