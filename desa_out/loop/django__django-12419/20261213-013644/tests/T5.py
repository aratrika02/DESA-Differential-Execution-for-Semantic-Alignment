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
from django.test import RequestFactory

def existing_header():
    request = RequestFactory().get('/some/url/')
    response = HttpResponse('ok')
    response['Referrer-Policy'] = 'unsafe-url'
    middleware = SecurityMiddleware(get_response=lambda req: HttpResponse('ok'))
    return middleware.process_response(request, response).get('Referrer-Policy')

case('existing_header', lambda: existing_header())
