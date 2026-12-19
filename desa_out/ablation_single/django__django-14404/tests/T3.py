from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    SECRET_KEY='not-a-secret', ALLOWED_HOSTS=['*'], ROOT_URLCONF=__name__,
    APPEND_SLASH=True, FORCE_SCRIPT_NAME='/FORCED_PREFIX/',
    INSTALLED_APPS=['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages'],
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
urlpatterns = [path('admin/some-view/', lambda request: HttpResponse('ok')), path('admin/', site.urls)]

def redirect():
    response = Client().get('/admin/some-view', SCRIPT_NAME='/PREFIX/')
    observe('status', response.status_code)
    return response.get('Location')

case('location', lambda: redirect())
