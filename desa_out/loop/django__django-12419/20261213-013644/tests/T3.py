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

from django.core.checks import run_checks

case('default_policy_diagnostics', lambda: sorted(
    message.id
    for message in run_checks(tags=['security'], include_deployment_checks=True)
    if message.id in ('security.W022', 'security.E023')
))
