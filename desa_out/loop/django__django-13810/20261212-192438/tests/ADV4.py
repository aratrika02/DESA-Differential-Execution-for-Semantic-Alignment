from desa_obs import case, observe
import asyncio
import sys
import types

from django.conf import settings
settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urls', MIDDLEWARE=['repro_mw.SkipSync', 'repro_mw.dual'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
import django
django.setup()

from django.core.exceptions import MiddlewareNotUsed
from django.core.handlers.asgi import ASGIHandler
from django.http import HttpResponse
from django.urls import path

urls = types.ModuleType('repro_urls')
urls.urlpatterns = [path('', lambda request: HttpResponse('OK'))]
sys.modules['repro_urls'] = urls


class SkipSync:
    sync_capable = True
    async_capable = False

    def __init__(self, get_response):
        raise MiddlewareNotUsed('skip me')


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
sys.modules['repro_mw'] = mw


async def call_app():
    app = ASGIHandler()
    sent = []
    state = {'n': 0}

    async def receive():
        state['n'] += 1
        if state['n'] == 1:
            return {'type': 'http.request', 'body': b'', 'more_body': False}
        await asyncio.sleep(3600)

    async def send(message):
        sent.append(message)

    scope = {
        'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1',
        'method': 'GET', 'scheme': 'http', 'path': '/', 'raw_path': b'/',
        'query_string': b'', 'headers': [(b'host', b'testserver')],
        'server': ('testserver', 80), 'client': ('127.0.0.1', 1234),
    }
    await app(scope, receive, send)
    start = [m for m in sent if m['type'] == 'http.response.start'][0]
    body = b''.join(m.get('body', b'') for m in sent if m['type'] == 'http.response.body')
    active = any(k.lower() == b'x-active' and v == b'yes' for k, v in start['headers'])
    return [start['status'], body.decode('ascii'), active]


def run():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(asyncio.wait_for(call_app(), 20))
    finally:
        loop.close()
        asyncio.set_event_loop(None)


case('asgi_app_response', lambda: run())
