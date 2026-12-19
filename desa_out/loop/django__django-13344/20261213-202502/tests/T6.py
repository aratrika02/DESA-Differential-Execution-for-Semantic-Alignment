from desa_obs import case, observe
import django
from asgiref.sync import async_to_sync
from django.conf import settings

settings.configure(SECRET_KEY='test', ALLOWED_HOSTS=['testserver'], ROOT_URLCONF=__name__, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=[__name__ + '.Outer', __name__ + '.SyncOnly'])
django.setup()

from django.http import HttpResponse
from django.test import AsyncClient
from django.urls import path
from django.utils.deprecation import MiddlewareMixin

seen = {}

class Outer(MiddlewareMixin):
    def process_response(self, request, response):
        seen['header'] = response['X-Sync-Result']
        return response

class SyncOnly:
    sync_capable = True
    async_capable = False

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response['X-Sync-Result'] = 'applied'
        return response

async def view(request):
    return HttpResponse('ok')

urlpatterns = [path('', view)]

case('async_request', lambda: async_to_sync(AsyncClient().get)('/').status_code)
observe('downstream_header', seen.get('header'))
