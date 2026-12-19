from desa_obs import case, observe
import asyncio
import sys
import types

from django.conf import settings
settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urls', MIDDLEWARE=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
import django
django.setup()

from django.core.exceptions import MiddlewareNotUsed
from django.core.handlers.base import BaseHandler

modes = []


class SkipSync:
    sync_capable = True
    async_capable = False

    def __init__(self, get_response):
        raise MiddlewareNotUsed


class SkipAsync:
    sync_capable = False
    async_capable = True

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
mw.SkipAsync = SkipAsync
mw.dual = dual
sys.modules['repro_mw'] = mw


def load(middleware, is_async):
    del modes[:]
    settings.MIDDLEWARE = middleware
    handler = BaseHandler()
    handler.load_middleware(is_async=is_async)
    return handler


def async_mode():
    handler = load(['repro_mw.dual', 'repro_mw.SkipSync'], True)
    observe('async_chain_top_is_coroutine', bool(asyncio.iscoroutinefunction(handler._middleware_chain)))
    return modes[-1]


def sync_mode():
    handler = load(['repro_mw.dual', 'repro_mw.SkipAsync'], False)
    observe('sync_chain_top_is_coroutine', bool(asyncio.iscoroutinefunction(handler._middleware_chain)))
    return modes[-1]


def adapt():
    h = BaseHandler()

    def f(x):
        return x

    return [
        bool(asyncio.iscoroutinefunction(h.adapt_method_mode(True, f))),
        bool(asyncio.iscoroutinefunction(h.adapt_method_mode(False, f))),
    ]


case('async_mode_next_is_async', lambda: async_mode())
case('sync_mode_next_is_async', lambda: sync_mode())
case('adapt_results', lambda: adapt())
