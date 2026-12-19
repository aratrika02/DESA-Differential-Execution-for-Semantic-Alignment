from desa_obs import case, observe
import asyncio

import django
from django.conf import settings

settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=[], INSTALLED_APPS=[])
django.setup()

from django.http import HttpResponse
from django.views import View

class AsyncDemo(View):
    async def post(self, request):
        return HttpResponse('ok')

class SyncDemo(View):
    def post(self, request):
        return HttpResponse('ok')

class MixedDemo(AsyncDemo):
    def get(self, request):
        return HttpResponse('ok')

case('async_callback_is_coroutine_function', lambda: asyncio.iscoroutinefunction(AsyncDemo.as_view()))
case('sync_callback_is_coroutine_function', lambda: asyncio.iscoroutinefunction(SyncDemo.as_view()))
case('mixed_as_view', lambda: MixedDemo.as_view())
