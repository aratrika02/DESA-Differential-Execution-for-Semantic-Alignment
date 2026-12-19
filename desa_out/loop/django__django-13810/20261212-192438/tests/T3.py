from desa_obs import case, observe
import asyncio
import sys
import types

from django.conf import settings
settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urls', MIDDLEWARE=['repro_mw.dual', 'repro_mw.SkipSync'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
import django
django.setup()

from django.core.exceptions import MiddlewareNotUsed
from django.core.handlers.asgi import ASGIHandler
from django.http import HttpResponse
from django.urls import path

urls = types.ModuleType('repro_urls')
urls.urlpatterns = [path('', lambda request: HttpResponse('OK'))]
sys.modules[urls.__name__] = urls

modes = []


class SkipSync:
    sync_capable = True
    async_capable = False

    def __init__(self, get_response):
        raise MiddlewareNotUsed


def dual(get_response):
    is_async = asyncio.iscoroutinefunction(get_response)
    modes.append(is_async)
    if is_async:
        async def handle(request):
            return await get_response(request)
    else:
        def handle(request):
            return get_response(request)
    return handle


dual.sync_capable = dual.async_capable = True
mw = types.ModuleType('repro_mw')
mw.SkipSync = SkipSync
mw.dual = dual
sys.modules[mw.__name__] = mw


def load():
    ASGIHandler()
    return modes[-1]


case('downstream_is_async', lambda: load())
