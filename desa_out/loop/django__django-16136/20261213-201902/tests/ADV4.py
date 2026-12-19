from desa_obs import case, observe
import asyncio

import django
from django.conf import settings

settings.configure(DEBUG=False, SECRET_KEY='x', ALLOWED_HOSTS=['*'], DATABASES={}, MIDDLEWARE=[], INSTALLED_APPS=[])
django.setup()

from django.http import HttpResponse
from django.test import RequestFactory
from django.views import View


class AsyncPost(View):
    async def post(self, request):
        return HttpResponse('ok')


class SyncPost(View):
    def post(self, request):
        return HttpResponse('ok')


def allow_of(response):
    return sorted({m.strip() for m in response.get('Allow', '').split(',') if m.strip()})


rf = RequestFactory()


async def async_options():
    response = await AsyncPost.as_view()(rf.options('/x'))
    observe('async_options_allow', allow_of(response))
    return response.status_code


async def async_get():
    response = await AsyncPost.as_view()(rf.get('/x'))
    observe('async_get_allow', allow_of(response))
    return response.status_code


def sync_options():
    return SyncPost.as_view()(rf.options('/x')).status_code


case('async_options_status', lambda: asyncio.run(async_options()))
case('sync_options_status', sync_options)
case('async_get_status', lambda: asyncio.run(async_get()))
