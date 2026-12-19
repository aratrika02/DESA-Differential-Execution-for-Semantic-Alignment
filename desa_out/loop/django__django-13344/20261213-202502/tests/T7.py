from desa_obs import case, observe
import django
from asgiref.sync import async_to_sync
from django.conf import settings
from threading import get_ident

settings.configure(SECRET_KEY='test', DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
django.setup()

from django.http import HttpRequest, HttpResponse
from django.utils.deprecation import MiddlewareMixin

async def get_response(request):
    return HttpResponse('ok')

class BothHooks(MiddlewareMixin):
    def process_request(self, request):
        request.hook_thread = get_ident()

    def process_response(self, request, response):
        response.hook_thread = get_ident()
        return response

def run():
    originating_thread = get_ident()
    request = HttpRequest()
    response = async_to_sync(BothHooks(get_response))(request)
    return [request.hook_thread == originating_thread, response.hook_thread == originating_thread]

case('hooks_on_originating_thread', lambda: run())
