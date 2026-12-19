from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=False, SECRET_KEY='repro', ALLOWED_HOSTS=['*'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, MIDDLEWARE=[], INSTALLED_APPS=[])
django.setup()

from django.http import HttpResponse
from django.test import RequestFactory
from django.views import View

class Demo(View):
    def post(self, request):
        return HttpResponse('ok')

def sync_get():
    response = Demo.as_view()(RequestFactory().get('/demo'))
    observe('sync_get_allow', sorted({method.strip() for method in response.get('Allow', '').split(',') if method.strip()}))
    return response.status_code

case('sync_get_status', lambda: sync_get())
case('sync_direct_head_status', lambda: Demo().dispatch(RequestFactory().head('/demo')).status_code)
