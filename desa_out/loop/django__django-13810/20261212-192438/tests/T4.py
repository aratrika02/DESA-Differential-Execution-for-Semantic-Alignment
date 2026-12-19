from desa_obs import case, observe
import asyncio
import sys
import types

from django.conf import settings
settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urls', MIDDLEWARE=['repro_mw.SkipAsync', 'repro_mw.dual'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
import django
django.setup()

from django.core.exceptions import MiddlewareNotUsed
from django.http import HttpResponse
from django.test import Client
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


def run_request():
    response = Client().get('/')
    return [response.status_code, response.content.decode('ascii'), response.get('X-Active')]


case('sync_response', lambda: run_request())
