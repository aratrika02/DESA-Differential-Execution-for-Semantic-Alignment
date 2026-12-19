from desa_obs import case, observe
import asyncio

import django
from django.conf import settings

settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=[], INSTALLED_APPS=[])
django.setup()

from django.http import HttpResponse
from django.test import RequestFactory
from django.views import View

class Demo(View):
    async def post(self, request):
        return HttpResponse('ok')

async def post_demo():
    response = await Demo.as_view()(RequestFactory().post('/demo'))
    observe('post_body', response.content.decode(response.charset))
    return response.status_code

case('post_status', lambda: asyncio.run(post_demo()))
