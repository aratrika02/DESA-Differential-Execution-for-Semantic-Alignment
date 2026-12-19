from desa_obs import case, observe
import sys
import types
from django.conf import settings

settings.configure(SECRET_KEY='repro', ROOT_URLCONF='repro_urls', INSTALLED_APPS=[], MIDDLEWARE=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()

from django.http import HttpResponse
from django.urls import get_resolver, path, reverse

def view(request):
    return HttpResponse('ok')

for name, route in [('repro_urls', 'test/'), ('repro_other_urls', 'other/')]:
    urlconf = types.ModuleType(name)
    urlconf.urlpatterns = [path(route, view, name='test')]
    sys.modules[name] = urlconf

case('explicit_reverse', lambda: reverse('test', urlconf='repro_other_urls'))
case('explicit_resolve', lambda: get_resolver('repro_other_urls').resolve('/other/').url_name)
case('default_reverse', lambda: reverse('test'))
