from desa_obs import case, observe
import django
from asgiref.sync import async_to_sync
from django.conf import settings

settings.configure(SECRET_KEY='test', ALLOWED_HOSTS=['testserver'], ROOT_URLCONF=__name__, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=[])
django.setup()

from django.core.handlers.asgi import ASGIHandler
from django.http import HttpResponse
from django.test import override_settings
from django.urls import path
from django.utils.deprecation import MiddlewareMixin

seen = {}
current = ['']

class Outer(MiddlewareMixin):
    def process_response(self, request, response):
        k = current[0]
        seen[k + '_response'] = 'HttpResponse' if isinstance(response, HttpResponse) else type(response).__name__
        try:
            response['Access-Control-Allow-Origin'] = '*'
        except TypeError as exc:
            seen[k + '_assignment'] = type(exc).__name__
        else:
            seen[k + '_assignment'] = 'written'
        return response

def view(request):
    return HttpResponse('ok')

urlpatterns = [path('', view)]
scope = {'type': 'http', 'method': 'GET', 'path': '/', 'scheme': 'http', 'headers': [(b'host', b'testserver')]}

async def receive():
    return {'type': 'http.request', 'body': b'', 'more_body': False}

async def send(message):
    if message['type'] == 'http.response.start':
        seen[current[0] + '_status'] = message['status']

def run(key, mw):
    current[0] = key
    with override_settings(MIDDLEWARE=[__name__ + '.Outer', mw]):
        handler = ASGIHandler()
        async_to_sync(handler.__call__)(scope, receive, send)

case('update_run', lambda: run('update', 'django.middleware.cache.UpdateCacheMiddleware'))
case('fetch_run', lambda: run('fetch', 'django.middleware.cache.FetchFromCacheMiddleware'))
for k in ('update', 'fetch'):
    observe(k + '_response', seen.get(k + '_response'))
    observe(k + '_assignment', seen.get(k + '_assignment'))
    observe(k + '_status', seen.get(k + '_status'))
