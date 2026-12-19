from desa_obs import case, observe
import django
from asgiref.sync import async_to_sync
from django.conf import settings

settings.configure(SECRET_KEY='test', ALLOWED_HOSTS=['testserver'], ROOT_URLCONF=__name__, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=[__name__ + '.ReplaceResponse', 'django.middleware.common.CommonMiddleware'])
django.setup()

from django.http import HttpResponse
from django.test import AsyncClient
from django.urls import path
from django.utils.deprecation import MiddlewareMixin

seen = {}

class ReplaceResponse(MiddlewareMixin):
    def process_response(self, request, response):
        seen['status'] = response.status_code
        return HttpResponse('replacement', status=202)

async def view(request):
    return HttpResponse('original', status=201)

urlpatterns = [path('', view)]

case('client_status', lambda: async_to_sync(AsyncClient().get)('/').status_code)
observe('status_seen_in_hook', seen.get('status'))
