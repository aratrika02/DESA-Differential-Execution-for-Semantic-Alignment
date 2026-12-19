from desa_obs import case, observe
import django
from asgiref.sync import async_to_sync
from django.conf import settings

settings.configure(SECRET_KEY='test', ALLOWED_HOSTS=['testserver'], ROOT_URLCONF=__name__, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=[__name__ + '.Outer', 'django.middleware.cache.CacheMiddleware'])
django.setup()

from django.core.handlers.asgi import ASGIHandler, ASGIRequest
from django.http import HttpResponse
from django.urls import path
from django.utils.deprecation import MiddlewareMixin

seen = {}

class Outer(MiddlewareMixin):
    def process_response(self, request, response):
        seen['request'] = isinstance(request, ASGIRequest)
        seen['response'] = 'HttpResponse' if isinstance(response, HttpResponse) else type(response).__name__
        try:
            response['Access-Control-Allow-Origin'] = '*'
        except TypeError as exc:
            seen['assignment'] = type(exc).__name__
        else:
            seen['assignment'] = 'written'
        return response

def view(request):
    return HttpResponse('ok')

urlpatterns = [path('', view)]
scope = {'type': 'http', 'method': 'GET', 'path': '/', 'scheme': 'http', 'headers': [(b'host', b'testserver')]}

async def receive():
    return {'type': 'http.request', 'body': b'', 'more_body': False}

async def send(message):
    if message['type'] == 'http.response.start':
        seen['status'] = message['status']
        seen['header'] = next((v.decode('latin1') for n, v in message['headers'] if n.lower() == b'access-control-allow-origin'), None)

case('asgi_request', lambda: async_to_sync(ASGIHandler().__call__)(scope, receive, send))
observe('hook_request', seen.get('request'))
observe('hook_response', seen.get('response'))
observe('header_assignment', seen.get('assignment'))
observe('sent_header', seen.get('header'))
observe('sent_status', seen.get('status'))
