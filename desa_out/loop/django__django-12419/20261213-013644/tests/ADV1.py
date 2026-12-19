from desa_obs import case, observe
import sys, types
import django
from django.conf import settings

settings.configure(
    DEBUG=False,
    SECRET_KEY='test-secret-key',
    ALLOWED_HOSTS=['testserver'],
    MIDDLEWARE=[
        'django.middleware.security.SecurityMiddleware',
        'django.middleware.csrf.CsrfViewMiddleware',
    ],
    INSTALLED_APPS=[],
    ROOT_URLCONF='adv_urlmod',
)

from django.http import HttpResponse
from django.urls import path

def ok_view(request):
    return HttpResponse('ok')

def own_view(request):
    r = HttpResponse('ok')
    r['Referrer-Policy'] = 'unsafe-url'
    return r

mod = types.ModuleType('adv_urlmod')
mod.urlpatterns = [
    path('ok/', ok_view),
    path('post/', ok_view),
    path('own/', own_view),
]
sys.modules['adv_urlmod'] = mod

django.setup()

from django.test import Client, override_settings

def get_default_header():
    return Client().get('/ok/').get('Referrer-Policy')

def csrf_resp():
    return Client(enforce_csrf_checks=True).post('/post/', {'a': 'b'})

def view_set_header():
    return Client().get('/own/').get('Referrer-Policy')

def explicit_policy_header():
    with override_settings(SECURE_REFERRER_POLICY='strict-origin'):
        return Client().get('/ok/').get('Referrer-Policy')

case('get_default_header', get_default_header)
case('csrf_fail_status', lambda: csrf_resp().status_code)
case('csrf_fail_header', lambda: csrf_resp().get('Referrer-Policy'))
case('view_set_header', view_set_header)
case('explicit_policy_header', explicit_policy_header)
