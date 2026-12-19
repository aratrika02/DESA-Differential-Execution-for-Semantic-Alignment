from desa_obs import case, observe
import asyncio

import django
from django.conf import settings

settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=[], INSTALLED_APPS=[])
django.setup()

from django.http import HttpResponse
from django.test import RequestFactory
from django.views import View

class AsyncDemo(View):
    async def post(self, request):
        return HttpResponse('ok')

class SyncDemo(View):
    def post(self, request):
        return HttpResponse('ok')

def options_status(label, response):
    observe(label + '_options_allow', sorted({method.strip() for method in response.get('Allow', '').split(',') if method.strip()}))
    return response.status_code

async def async_options():
    response = await AsyncDemo().options(RequestFactory().options('/demo'))
    return options_status('async', response)

def sync_options():
    response = SyncDemo().options(RequestFactory().options('/demo'))
    return options_status('sync', response)

case('async_options_status', lambda: asyncio.run(async_options()))
case('sync_options_status', lambda: sync_options())
