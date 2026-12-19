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
    MIDDLEWARE=['django.middleware.common.CommonMiddleware'], USE_TZ=True,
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
site2 = PermissiveAdminSite(name='other')
site2.final_catch_all_view = False

urlpatterns = [
    path('admin/some-view/', lambda request: HttpResponse('ok')),
    path('admin/', site.urls),
    path('other/some-view/', lambda request: HttpResponse('ok')),
    path('other/', site2.urls),
]


def catchall():
    response = Client().get('/admin/some-view?x=1')
    observe('catchall_path', urlsplit(response.get('Location', '')).path)
    return response.status_code


def nofinal():
    response = Client().get('/other/some-view?x=1')
    observe('nofinal_path', urlsplit(response.get('Location', '')).path)
    return response.status_code


case('catchall_status', catchall)
case('nofinal_status', nofinal)
