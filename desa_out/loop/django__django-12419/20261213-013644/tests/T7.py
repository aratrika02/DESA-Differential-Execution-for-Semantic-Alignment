from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=False,
    SECRET_KEY='test-secret-key',
    ALLOWED_HOSTS=['*'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    MIDDLEWARE=['django.middleware.security.SecurityMiddleware'],
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    ROOT_URLCONF=None,
)
django.setup()

from django.http import HttpResponse
from django.middleware.security import SecurityMiddleware
from django.test import RequestFactory, override_settings

def fallback_header(policy):
    with override_settings(SECURE_REFERRER_POLICY=policy):
        request = RequestFactory().get('/some/url/')
        middleware = SecurityMiddleware(get_response=lambda req: HttpResponse('ok'))
        return middleware.process_response(request, HttpResponse('ok')).get('Referrer-Policy')

case('string_fallback', lambda: fallback_header('strict-origin, origin'))
case('list_fallback', lambda: fallback_header(['strict-origin', 'origin']))
case('tuple_fallback', lambda: fallback_header(('strict-origin', 'origin')))
