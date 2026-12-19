from desa_obs import case, observe
import asyncio
import inspect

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


async def via_as_view():
    response = await AsyncPost.as_view()(RequestFactory().get('/x'))
    return response.status_code


async def async_direct():
    result = AsyncPost().http_method_not_allowed(RequestFactory().get('/x'))
    if inspect.isawaitable(result):
        result = await result
    observe('async_direct_allow', allow_of(result))
    return result.status_code


def sync_direct():
    result = SyncPost().http_method_not_allowed(RequestFactory().get('/x'))
    observe('sync_direct_is_awaitable', inspect.isawaitable(result))
    return result.status_code


case('async_view_get_status', lambda: asyncio.run(via_as_view()))
case('async_direct_status', lambda: asyncio.run(async_direct()))
case('sync_direct_status', sync_direct)
