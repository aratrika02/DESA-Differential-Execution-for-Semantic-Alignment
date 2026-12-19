from desa_obs import case, observe
import django
from asgiref.sync import async_to_sync
from django.conf import settings

settings.configure(SECRET_KEY='test', ALLOWED_HOSTS=['testserver'], ROOT_URLCONF=__name__, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=['django.middleware.security.SecurityMiddleware', __name__ + '.Dummy'])
django.setup()

from django.core.handlers.asgi import ASGIHandler
from django.http import HttpResponse
from django.urls import path
from django.utils.deprecation import MiddlewareMixin

seen = {}

class Dummy(MiddlewareMixin):
    def process_response(self, request, response):
        seen['response'] = isinstance(response, HttpResponse)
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

case('asgi_request', lambda: async_to_sync(ASGIHandler().__call__)(scope, receive, send))
observe('hook_received_response', seen.get('response'))
observe('asgi_status', seen.get('status'))
