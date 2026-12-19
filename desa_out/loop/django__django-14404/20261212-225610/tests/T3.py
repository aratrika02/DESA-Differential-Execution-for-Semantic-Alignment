from desa_obs import case, observe
from urllib.parse import urlsplit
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

class PermissiveAdminSite(AdminSite):
    def has_permission(self, request):
        return True

site = PermissiveAdminSite(name='admin')
urlpatterns = [path('admin/some-view/', lambda request: HttpResponse('ok')),
               path('admin/', site.urls)]

def fetch():
    response = Client().get('/admin/some-view?x=1&y=2')
    observe('target_path', urlsplit(response.get('Location', '')).path)
    return response.status_code

case('missing_slash_status', lambda: fetch())
