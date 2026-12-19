from desa_obs import case, observe
import sys
import types

import django
from django.conf import settings

settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urlconf', DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=[], INSTALLED_APPS=[])
django.setup()

from django.http import HttpResponse
from django.test import Client
from django.urls import path
from django.views import View

class Demo(View):
    async def post(self, request):
        return HttpResponse('ok')

def send_dispatch_verb():
    urlconf = types.ModuleType('repro_urlconf')
    urlconf.urlpatterns = [path('demo', Demo.as_view())]
    sys.modules['repro_urlconf'] = urlconf
    return Client().generic('DISPATCH', '/demo').status_code

case('dispatch_verb_status', lambda: send_dispatch_verb())
