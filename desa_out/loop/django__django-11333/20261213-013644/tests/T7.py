from desa_obs import case, observe
import sys
import types
from django.conf import settings

settings.configure(DEBUG=False, SECRET_KEY='repro', ROOT_URLCONF='repro_urls', INSTALLED_APPS=[], MIDDLEWARE=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()

from django.core.handlers.exception import response_for_exception
from django.http import Http404, HttpRequest, HttpResponse
from django.urls import set_urlconf

def handler404(request, exception):
    return HttpResponse('custom missing', status=404)

urlconf = types.ModuleType('repro_urls')
urlconf.urlpatterns = []
urlconf.handler404 = handler404
sys.modules[urlconf.__name__] = urlconf

def exercise():
    set_urlconf(None)
    request = HttpRequest()
    request.path = '/missing/'
    response = response_for_exception(request, Http404('missing'))
    observe('error_status', response.status_code)
    observe('error_body', response.content.decode('utf-8'))

case('outside_request_404', lambda: exercise())
