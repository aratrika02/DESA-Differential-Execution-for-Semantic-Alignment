from desa_obs import case, observe
import asyncio
import sys
import types

from django.conf import settings
settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urls', MIDDLEWARE=['repro_mw.skip_async', 'repro_mw.dual'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
import django
django.setup()

from django.core.exceptions import MiddlewareNotUsed
from django.core.handlers.wsgi import WSGIHandler
from django.core.handlers.asgi import ASGIHandler
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import path
from django.utils.decorators import (
    async_only_middleware, sync_and_async_middleware, sync_only_middleware,
)

urls = types.ModuleType('repro_urls')
urls.urlpatterns = [path('', lambda request: HttpResponse('OK'))]
sys.modules['repro_urls'] = urls


@async_only_middleware
def skip_async(get_response):
    raise MiddlewareNotUsed


@sync_only_middleware
def skip_sync(get_response):
    raise MiddlewareNotUsed


@sync_and_async_middleware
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


mw = types.ModuleType('repro_mw')
mw.skip_async = skip_async
mw.skip_sync = skip_sync
mw.dual = dual
sys.modules['repro_mw'] = mw


def wsgi_request():
    settings.MIDDLEWARE = ['repro_mw.skip_async', 'repro_mw.dual']
    captured = {}

    def start_response(status, headers, exc_info=None):
        captured['status'] = status
        captured['headers'] = dict(headers)

    environ = RequestFactory().get('/').environ
    result = WSGIHandler()(environ, start_response)
    body = b''.join(result).decode('ascii')
    return [captured['status'], body, captured['headers'].get('X-Active')]


def asgi_chain():
    settings.MIDDLEWARE = ['repro_mw.skip_sync', 'repro_mw.dual']
    handler = ASGIHandler()
    return bool(asyncio.iscoroutinefunction(handler._middleware_chain))


case('wsgi_response', lambda: wsgi_request())
case('asgi_chain_is_coroutine', lambda: asgi_chain())
