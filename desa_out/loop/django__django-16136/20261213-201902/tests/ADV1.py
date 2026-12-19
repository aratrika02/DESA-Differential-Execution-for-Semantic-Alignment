from desa_obs import case, observe
import asyncio

import django
from django.conf import settings

settings.configure(DEBUG=False, SECRET_KEY='x', ALLOWED_HOSTS=['*'], DATABASES={}, MIDDLEWARE=[], INSTALLED_APPS=[])
django.setup()

from django.http import HttpResponse
from django.test import RequestFactory
from django.views import View


class AsyncGetOnly(View):
    async def get(self, request):
        return HttpResponse('ok')


def allow_of(response):
    return sorted({m.strip() for m in response.get('Allow', '').split(',') if m.strip()})


async def call(method):
    rf = RequestFactory()
    request = getattr(rf, method)('/x')
    response = await AsyncGetOnly.as_view()(request)
    if method == 'put':
        observe('put_allow', allow_of(response))
    return response.status_code


case('put_status', lambda: asyncio.run(call('put')))
case('post_status', lambda: asyncio.run(call('post')))
case('get_status', lambda: asyncio.run(call('get')))


def allowed():
    v = AsyncGetOnly()
    observe('allowed_methods', sorted(v._allowed_methods()))
    return None


case('allowed_call', allowed)
