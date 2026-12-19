from desa_obs import case, observe
import io
import sys
import types

import django
from django.conf import settings

settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], ROOT_URLCONF='repro_urlconf', DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=[], INSTALLED_APPS=[])
django.setup()

from django.core.handlers.wsgi import WSGIHandler
from django.http import HttpResponse
from django.urls import path
from django.views import View

class Demo(View):
    async def post(self, request):
        return HttpResponse('ok')

def get_demo():
    urlconf = types.ModuleType('repro_urlconf')
    urlconf.urlpatterns = [path('demo', Demo.as_view())]
    sys.modules['repro_urlconf'] = urlconf
    environ = {
        'REQUEST_METHOD': 'GET', 'PATH_INFO': '/demo', 'SCRIPT_NAME': '',
        'QUERY_STRING': '', 'SERVER_NAME': '127.0.0.1', 'SERVER_PORT': '8000',
        'SERVER_PROTOCOL': 'HTTP/1.1', 'HTTP_HOST': '127.0.0.1:8000',
        'wsgi.version': (1, 0), 'wsgi.url_scheme': 'http',
        'wsgi.input': io.BytesIO(b''), 'wsgi.errors': sys.stderr,
        'wsgi.multithread': False, 'wsgi.multiprocess': False, 'wsgi.run_once': False,
        'CONTENT_TYPE': 'text/plain', 'CONTENT_LENGTH': '0',
    }
    statuses = []
    allowed = set()

    def start_response(status, headers):
        statuses.append(int(status.split()[0]))
        for name, value in headers:
            if name.lower() == 'allow':
                allowed.update(method.strip() for method in value.split(',') if method.strip())

    response = WSGIHandler()(environ, start_response)
    response.close()
    observe('get_allow', sorted(allowed))
    return statuses[0]

case('get_status', lambda: get_demo())
