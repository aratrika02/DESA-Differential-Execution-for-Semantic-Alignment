from desa_obs import case, observe
from urllib.parse import parse_qs, urlsplit
import django
from django.conf import settings

settings.configure(
    DEBUG=True, SECRET_KEY='not-a-secret', ALLOWED_HOSTS=['*'],
    ROOT_URLCONF=__name__, APPEND_SLASH=True, FORCE_SCRIPT_NAME='/script',
    INSTALLED_APPS=['django.contrib.admin', 'django.contrib.auth',
                    'django.contrib.contenttypes', 'django.contrib.sessions',
                    'django.contrib.messages'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    MIDDLEWARE=[], USE_TZ=True,
)
django.setup()

from django.contrib.admin import AdminSite
from django.http import HttpResponse
from django.test import Client
from django.urls import path

class DenyingAdminSite(AdminSite):
    def has_permission(self, request):
        return False

site = DenyingAdminSite(name='admin')
urlpatterns = [path('denying/some-view/', lambda request: HttpResponse('ok')),
               path('denying/', site.urls)]

def fetch():
    response = Client().get('/denying/some-view')
    target = urlsplit(response.get('Location', ''))
    observe('login_path', target.path)
    observe('next', parse_qs(target.query).get('next'))
    return response.status_code

case('denied_status', lambda: fetch())
