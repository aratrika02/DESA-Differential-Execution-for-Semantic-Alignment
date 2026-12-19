from desa_obs import case, observe
from functools import wraps

from django.conf import settings
if not settings.configured:
    settings.configure(
        DEBUG=True,
        SECRET_KEY='x',
        ALLOWED_HOSTS=['testserver'],
        INSTALLED_APPS=[
            'django.contrib.auth',
            'django.contrib.contenttypes',
            'django.contrib.admin',
            'django.contrib.sessions',
            'django.contrib.messages',
        ],
        USE_TZ=True,
    )
import django
django.setup()

from django.contrib.admin.sites import AdminSite
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory
from django.utils.decorators import method_decorator


def logger_dec(func):
    @wraps(func)
    def inner(*args, **kwargs):
        return func.__name__ + ':' + func(*args, **kwargs)
    return inner


class Mine:
    @method_decorator(logger_dec)
    def ping(self):
        return 'pong'


class Site(AdminSite):
    def each_context(self, request):
        return {}


def login():
    request = RequestFactory().get('/admin/login/?next=/')
    request.user = AnonymousUser()
    response = Site().login(request)
    observe('login_status', response.status_code)
    observe('login_never_cache', 'max-age=0' in response['Cache-Control'])
    return response.status_code


case('ping_result', lambda: Mine().ping())
case('login_call', login)
