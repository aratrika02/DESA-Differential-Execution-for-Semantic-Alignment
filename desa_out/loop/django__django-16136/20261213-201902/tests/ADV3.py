from desa_obs import case, observe
import asyncio

import django
from django.conf import settings

settings.configure(DEBUG=False, SECRET_KEY='x', ALLOWED_HOSTS=['*'], DATABASES={}, MIDDLEWARE=[], INSTALLED_APPS=[])
django.setup()

from django.http import HttpResponse
from django.test import RequestFactory
from django.views import View
from django.views.decorators.http import require_http_methods


@require_http_methods(['GET'])
def func_view(request):
    return HttpResponse('ok')


class EmptyView(View):
    pass


class AsyncPost(View):
    async def post(self, request):
        return HttpResponse('ok')


def allow_of(response):
    return sorted({m.strip() for m in response.get('Allow', '').split(',') if m.strip()})


rf = RequestFactory()


def decorated_post():
    response = func_view(rf.post('/x'))
    observe('decorated_post_allow', allow_of(response))
    return response.status_code


def empty_get():
    observe('empty_view_is_async', EmptyView.view_is_async)
    response = EmptyView.as_view()(rf.get('/x'))
    observe('empty_view_allow', allow_of(response))
    return response.status_code


async def async_delete():
    response = await AsyncPost.as_view()(rf.delete('/x'))
    return response.status_code


case('decorated_post_status', decorated_post)
case('decorated_get_status', lambda: func_view(rf.get('/x')).status_code)
case('empty_view_status', empty_get)
case('async_delete_status', lambda: asyncio.run(async_delete()))
