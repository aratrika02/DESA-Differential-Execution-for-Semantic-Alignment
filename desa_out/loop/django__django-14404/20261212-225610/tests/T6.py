from desa_obs import case, observe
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
from django.views.decorators.common import no_append_slash

class PermissiveAdminSite(AdminSite):
    def has_permission(self, request):
        return True

@no_append_slash
def some_view(request):
    return HttpResponse('ok')

site = PermissiveAdminSite(name='admin')
urlpatterns = [path('admin/some-view/', some_view), path('admin/', site.urls)]

case('opt_out_status', lambda: Client().get('/admin/some-view').status_code)
