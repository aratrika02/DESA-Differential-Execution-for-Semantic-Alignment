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
    SECURE_REFERRER_POLICY='strict-origin',
)
django.setup()

from django.http import HttpResponse
from django.middleware.security import SecurityMiddleware
from django.test import RequestFactory

case('configured_header', lambda: SecurityMiddleware(
    get_response=lambda req: HttpResponse('ok')
).process_response(RequestFactory().get('/some/url/'), HttpResponse('ok')).get('Referrer-Policy'))
