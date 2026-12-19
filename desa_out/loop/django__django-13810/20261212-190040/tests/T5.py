from desa_obs import case, observe
import asyncio
import sys
import types

from django.conf import settings
settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urls', MIDDLEWARE=['repro_mw.Payment'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
import django
django.setup()

from django.http import HttpResponse
from django.test import AsyncClient
from django.urls import path

urls = types.ModuleType('repro_urls')
urls.urlpatterns = [path('', lambda request: HttpResponse('OK'))]
sys.modules[urls.__name__] = urls


class Payment:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.status_code = 402
        return response


mw = types.ModuleType('repro_mw')
mw.Payment = Payment
sys.modules[mw.__name__] = mw


def run_request():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        response = loop.run_until_complete(AsyncClient().get('/'))
        return [response.status_code, response.content.decode('ascii')]
    finally:
        loop.close()
        asyncio.set_event_loop(None)


case('adapted_response', lambda: run_request())
