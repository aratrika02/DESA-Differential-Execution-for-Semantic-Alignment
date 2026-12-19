import django
from django.conf import settings

settings.configure(
    DEBUG=False,
    SECRET_KEY='test-secret-key',
    ALLOWED_HOSTS=['*'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    MIDDLEWARE=[
        'django.middleware.security.SecurityMiddleware',
    ],
    INSTALLED_APPS=[
        'django.contrib.contenttypes',
        'django.contrib.auth',
    ],
    ROOT_URLCONF=None,
)
django.setup()

from django.conf import global_settings
from django.http import HttpResponse
from django.middleware.security import SecurityMiddleware
from django.test import RequestFactory

print("global_settings.SECURE_REFERRER_POLICY = %r" % (global_settings.SECURE_REFERRER_POLICY,))
print("settings.SECURE_REFERRER_POLICY = %r" % (settings.SECURE_REFERRER_POLICY,))

request = RequestFactory().get('/some/url/')
middleware = SecurityMiddleware(get_response=lambda req: HttpResponse('ok'))
response = middleware.process_response(request, HttpResponse('ok'))

value = response.get('Referrer-Policy')
print("Referrer-Policy header on response with default settings = %r" % (value,))

if value != 'same-origin':
    print("Expected the secure default 'same-origin', got %r" % (value,))
    print("BUG_REPRODUCED")
else:
    print("BUG_NOT_REPRODUCED")
