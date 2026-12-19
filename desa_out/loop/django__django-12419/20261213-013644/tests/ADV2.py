from desa_obs import case, observe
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
    ROOT_URLCONF=None,
)
django.setup()

from django.http import HttpResponse
from django.middleware.security import SecurityMiddleware
from django.middleware.csrf import CsrfViewMiddleware
from django.test import RequestFactory, override_settings

def ok_view(request):
    return HttpResponse('ok')

def sec_response(request):
    with override_settings(SECURE_HSTS_SECONDS=3600, SECURE_BROWSER_XSS_FILTER=True):
        mw = SecurityMiddleware(lambda r: HttpResponse('ok'))
    return mw.process_response(request, HttpResponse('ok'))

def https_resp():
    return sec_response(RequestFactory().get('/x/', secure=True))

def good_referer():
    token = 'a' * 32
    req = RequestFactory().post('/x/', {'csrfmiddlewaretoken': token}, secure=True,
                                HTTP_REFERER='https://testserver/page/')
    req.COOKIES[settings.CSRF_COOKIE_NAME] = token
    return CsrfViewMiddleware(lambda r: HttpResponse('ok')).process_view(req, ok_view, (), {})

def no_referer_resp():
    req = RequestFactory().post('/x/', {'a': 'b'}, secure=True)
    resp = CsrfViewMiddleware(lambda r: HttpResponse('ok')).process_view(req, ok_view, (), {})
    return req, resp

def no_referer_policy():
    req, resp = no_referer_resp()
    return sec_response(req).__class__ and SecurityMiddleware(lambda r: resp).process_response(req, resp).get('Referrer-Policy')

def explicit_none():
    with override_settings(SECURE_REFERRER_POLICY=None):
        mw = SecurityMiddleware(lambda r: HttpResponse('ok'))
    req = RequestFactory().get('/x/', secure=True)
    return mw.process_response(req, HttpResponse('ok')).get('Referrer-Policy')

case('https_default_header', lambda: https_resp().get('Referrer-Policy'))
case('https_hsts_header', lambda: https_resp().get('Strict-Transport-Security'))
case('https_xss_header', lambda: https_resp().get('X-XSS-Protection'))
case('csrf_good_referer_result', good_referer)
case('csrf_no_referer_status', lambda: no_referer_resp()[1].status_code)
case('csrf_no_referer_policy_header', no_referer_policy)
case('explicit_none_header', explicit_none)
