from desa_obs import case, observe
import asyncio
import sys
import types

from django.conf import settings
settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urls', MIDDLEWARE=['repro_mw.SkipSync', 'repro_mw.dual'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
import django
django.setup()

from django.core.exceptions import MiddlewareNotUsed
from django.http import HttpResponse
from django.test import AsyncClient
from django.urls import path

urls = types.ModuleType('repro_urls')
urls.urlpatterns = [path('', lambda request: HttpResponse('OK'))]
sys.modules[urls.__name__] = urls

class SkipSync:
    sync_capable = True
    async_capable = False

    def __init__(self, get_response):
        raise MiddlewareNotUsed('not used in this configuration')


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
mw.SkipSync = SkipSync
mw.dual = dual
sys.modules[mw.__name__] = mw


def run_request():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        response = loop.run_until_complete(AsyncClient().get('/'))
        return [response.status_code, response.content.decode('ascii'), response.get('X-Active')]
    finally:
        loop.close()
        asyncio.set_event_loop(None)


case('response', lambda: run_request())
