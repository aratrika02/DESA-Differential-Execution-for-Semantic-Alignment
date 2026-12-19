from desa_obs import case, observe
import asyncio
import sys
import types

from django.conf import settings
settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urls', MIDDLEWARE=['repro_mw.SkipAsync', 'repro_mw.dual'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
import django
django.setup()

from django.core.exceptions import MiddlewareNotUsed
from django.core.handlers.wsgi import WSGIHandler
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import path

urls = types.ModuleType('repro_urls')
urls.urlpatterns = [path('', lambda request: HttpResponse('OK'))]
sys.modules[urls.__name__] = urls


class SkipAsync:
    sync_capable = False
    async_capable = True

    def __init__(self, get_response):
        raise MiddlewareNotUsed


def dual(get_response):
    if asyncio.iscoroutinefunction(get_response):
        async def handle(request):
            response = await get_response(request)
            response['X-Active'] = 'yes'
            return response
    else:
        def handle(request):
            response = get_response(request)
            response['X-Active'] = 'yes'
            return response
    return handle


dual.sync_capable = dual.async_capable = True
mw = types.ModuleType('repro_mw')
mw.SkipAsync = SkipAsync
mw.dual = dual
sys.modules[mw.__name__] = mw


def run():
    environ = RequestFactory().get('/').environ
    captured = {}

    def start_response(status, headers, exc_info=None):
        captured['status'] = status
        captured['headers'] = dict(headers)

    handler = WSGIHandler()
    body = handler(environ, start_response)
    content = b''.join(body).decode('ascii')
    return [captured['status'], content, captured['headers'].get('X-Active')]


case('wsgi_response', lambda: run())
