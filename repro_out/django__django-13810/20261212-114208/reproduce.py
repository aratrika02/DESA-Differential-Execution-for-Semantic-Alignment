"""Reproduce: MiddlewareNotUsed poisons the middleware chain in ASGI context.

A sync-only middleware (``async_capable = False``) that raises
``MiddlewareNotUsed`` in its ``__init__`` makes ``BaseHandler.load_middleware()``
overwrite ``handler`` with the *sync* adapted version of the chain
(``async_to_sync(...)``) and then ``continue``, leaving ``handler_is_async``
still ``True``.  The next iteration / the final adaptation therefore treats a
synchronous callable as if it were asynchronous, so the ASGI handler ends up
awaiting a synchronous callable instead of a coroutine.
"""
import asyncio
import sys
import types

from django.conf import settings

settings.configure(
    DEBUG=False,
    SECRET_KEY='repro',
    ALLOWED_HOSTS=['*'],
    ROOT_URLCONF='repro_urls',
    MIDDLEWARE=[],
    DATABASES={},
    INSTALLED_APPS=[],
)
import django  # noqa: E402
django.setup()

from django.core.exceptions import MiddlewareNotUsed  # noqa: E402
from django.http import HttpResponse  # noqa: E402
from django.urls import path  # noqa: E402


def index(request):
    return HttpResponse('OK')


urls = types.ModuleType('repro_urls')
urls.urlpatterns = [path('', index)]
sys.modules['repro_urls'] = urls

mw = types.ModuleType('repro_mw')


class SyncOnlyNotUsedMiddleware:
    """Sync-only middleware that opts out of the stack (as in the issue)."""
    sync_capable = True
    async_capable = False

    def __init__(self, get_response):
        raise MiddlewareNotUsed('not used in this configuration')


class SyncAndAsyncMiddleware:
    """Ordinary middleware that supports both modes."""
    sync_capable = True
    async_capable = True

    def __init__(self, get_response):
        self.get_response = get_response

    async def __call__(self, request):
        return await self.get_response(request)


mw.SyncOnlyNotUsedMiddleware = SyncOnlyNotUsedMiddleware
mw.SyncAndAsyncMiddleware = SyncAndAsyncMiddleware
sys.modules['repro_mw'] = mw

from django.test import AsyncClient  # noqa: E402


def run_scenario(middleware):
    """Load the middleware in async mode and issue one ASGI request."""
    settings.MIDDLEWARE = middleware
    client = AsyncClient()

    async def main():
        return await client.get('/')

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        response = loop.run_until_complete(main())
    except TypeError as exc:
        # The exception reported in the issue.
        return client.handler, None, exc
    except RuntimeError as exc:
        # Same poisoned chain, but this asgiref version refuses to run
        # async_to_sync() inside a running event loop instead of returning
        # the HttpResponse that then cannot be awaited.
        return client.handler, None, exc
    finally:
        loop.close()
    return client.handler, response, None


print('--- control: the same middleware stack without the unused middleware ---')
handler, response, exc = run_scenario(['repro_mw.SyncAndAsyncMiddleware'])
print('request result: %r' % (
    'status %s' % response.status_code if response is not None else exc,
))
print('top of chain is a coroutine function: %s' % (
    asyncio.iscoroutinefunction(handler._middleware_chain),
))

print()
print('--- bug: sync-only middleware raising MiddlewareNotUsed, then the same '
      'middleware ---')
handler, response, exc = run_scenario([
    'repro_mw.SyncOnlyNotUsedMiddleware',
    'repro_mw.SyncAndAsyncMiddleware',
])
chain = handler._middleware_chain
chain_is_async = asyncio.iscoroutinefunction(chain)
print('top of chain: %r' % (chain,))
print('top of chain is a coroutine function: %s' % chain_is_async)
if exc is not None:
    print('request raised %s: %s' % (type(exc).__name__, exc))
else:
    print('request returned status %s with content %r' % (
        response.status_code, response.content[:20],
    ))

reproduced = False
if not chain_is_async:
    print('The async middleware chain is a synchronous callable: it was '
          'poisoned by MiddlewareNotUsed.')
    reproduced = True
if isinstance(exc, TypeError) and "can't be used in 'await' expression" in str(exc):
    reproduced = True
if isinstance(exc, RuntimeError) and 'AsyncToSync' in str(exc):
    reproduced = True

print('BUG_REPRODUCED' if reproduced else 'BUG_NOT_REPRODUCED')
