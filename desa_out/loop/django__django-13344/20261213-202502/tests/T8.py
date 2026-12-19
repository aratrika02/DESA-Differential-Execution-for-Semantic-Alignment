from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(SECRET_KEY='test', ALLOWED_HOSTS=['testserver'], ROOT_URLCONF=__name__, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=[__name__ + '.AddHeader', 'django.middleware.security.SecurityMiddleware'])
django.setup()

from django.http import HttpResponse
from django.test import Client
from django.urls import path
from django.utils.deprecation import MiddlewareMixin

class AddHeader(MiddlewareMixin):
    def process_response(self, request, response):
        response['X-Hook-Result'] = 'applied'
        return response

def view(request):
    return HttpResponse('ok')

urlpatterns = [path('', view)]

def run():
    response = Client().get('/')
    return {'status': response.status_code, 'hook_header': response.get('X-Hook-Result')}

case('sync_response', lambda: run())
