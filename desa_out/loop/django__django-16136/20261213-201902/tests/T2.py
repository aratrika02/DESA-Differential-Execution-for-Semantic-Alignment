from desa_obs import case, observe
import asyncio
import sys
import types

import django
from django.conf import settings

settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urlconf', DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=[], INSTALLED_APPS=[])
django.setup()

from django.http import HttpResponse
from django.test import AsyncClient
from django.urls import path
from django.views import View

class Demo(View):
    async def post(self, request):
        return HttpResponse('ok')

async def get_demo():
    urlconf = types.ModuleType('repro_urlconf')
    urlconf.urlpatterns = [path('demo', Demo.as_view())]
    sys.modules['repro_urlconf'] = urlconf
    response = await AsyncClient(raise_request_exception=False).get('/demo')
    return response.status_code

case('async_get_status', lambda: asyncio.run(get_demo()))
