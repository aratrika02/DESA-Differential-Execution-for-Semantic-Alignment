from desa_obs import case, observe
import asyncio
import sys
import types
from io import BytesIO

from django.conf import settings
settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urls', MIDDLEWARE=['repro_mw.SkipSync'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
import django
django.setup()

from django.core.exceptions import ImproperlyConfigured, MiddlewareNotUsed
from django.core.handlers.asgi import ASGIHandler, ASGIRequest
from django.http import HttpResponse
from django.urls import path


def broken_view(request):
    raise ImproperlyConfigured('intentional configuration failure')


def server_error(request):
    return HttpResponse('configured error response', status=500)


urls = types.ModuleType('repro_urls')
urls.urlpatterns = [path('', broken_view)]
urls.handler500 = server_error
sys.modules[urls.__name__] = urls


class SkipSync:
    sync_capable = True
    async_capable = False

    def __init__(self, get_response):
        raise MiddlewareNotUsed


mw = types.ModuleType('repro_mw')
mw.SkipSync = SkipSync
sys.modules[mw.__name__] = mw


async def request_error():
    request = ASGIRequest({'type': 'http', 'method': 'GET', 'path': '/', 'headers': [], 'query_string': b''}, BytesIO())
    response = await ASGIHandler().get_response_async(request)
    return [response.status_code, response.content.decode('ascii')]


def run_request():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(request_error())
    finally:
        loop.close()
        asyncio.set_event_loop(None)


case('error_response', lambda: run_request())
