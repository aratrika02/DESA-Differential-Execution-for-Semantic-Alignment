from desa_obs import case, observe
import asyncio
import sys
import types

import django
from django.conf import settings

calls = []

from django.utils.deprecation import MiddlewareMixin


class Mw(MiddlewareMixin):
    def process_view(self, request, view_func, args, kwargs):
        calls.append(request.path)
        return None


mwmod = types.ModuleType('repro_mw')
mwmod.Mw = Mw
sys.modules['repro_mw'] = mwmod

settings.configure(DEBUG=False, SECRET_KEY='x', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urlconf', DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=['repro_mw.Mw'], INSTALLED_APPS=[])
django.setup()

from django.http import HttpResponse
from django.test import AsyncClient
from django.urls import path
from django.views import View


class AsyncPost(View):
    async def post(self, request):
        return HttpResponse('ok')


class SyncPost(View):
    def post(self, request):
        return HttpResponse('ok')


urlconf = types.ModuleType('repro_urlconf')
urlconf.urlpatterns = [path('a', AsyncPost.as_view()), path('s', SyncPost.as_view())]
sys.modules['repro_urlconf'] = urlconf


def allow_of(response):
    return sorted({m.strip() for m in response.get('Allow', '').split(',') if m.strip()})


async def get(url, label):
    response = await AsyncClient(raise_request_exception=False).get(url)
    observe(label + '_allow', allow_of(response))
    return response.status_code


case('async_view_status', lambda: asyncio.run(get('/a', 'async_view')))
case('sync_view_status', lambda: asyncio.run(get('/s', 'sync_view')))
observe('view_middleware_calls', len(calls))
