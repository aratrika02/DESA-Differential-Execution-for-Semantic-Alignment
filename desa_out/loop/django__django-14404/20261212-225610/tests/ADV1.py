from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True, SECRET_KEY='not-a-secret', ALLOWED_HOSTS=['*'],
    ROOT_URLCONF=__name__, APPEND_SLASH=True, FORCE_SCRIPT_NAME=None,
    INSTALLED_APPS=['django.contrib.admin', 'django.contrib.auth',
                    'django.contrib.contenttypes', 'django.contrib.sessions',
                    'django.contrib.messages'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    MIDDLEWARE=[], USE_TZ=True,
)
django.setup()

from django.contrib.admin import AdminSite
from django.http import HttpResponse, Http404
from django.test import RequestFactory
from django.test.utils import override_settings
from django.urls import path


class PermissiveAdminSite(AdminSite):
    def has_permission(self, request):
        return True


site = PermissiveAdminSite(name='admin')
urlpatterns = [path('admin/some-view/', lambda request: HttpResponse('ok')),
               path('admin/', site.urls)]

rf = RequestFactory()


def forced():
    with override_settings(FORCE_SCRIPT_NAME='/script'):
        request = rf.get('/admin/some-view')
        response = site.catch_all_view(request, 'some-view')
        observe('forced_location', response.url)
        return response.status_code


def sn_only():
    request = rf.get('/admin/some-view', SCRIPT_NAME='/sn')
    response = site.catch_all_view(request, 'some-view')
    observe('sn_location', response.url)
    return response.status_code


def noscript():
    request = rf.get('/admin/some-view')
    response = site.catch_all_view(request, 'some-view')
    return response.url


def unknown():
    with override_settings(FORCE_SCRIPT_NAME='/script'):
        request = rf.get('/admin/nothing-here')
        try:
            site.catch_all_view(request, 'nothing-here')
        except Http404:
            return 'Http404'
        return 'no exception'


case('forced_status', forced)
case('sn_status', sn_only)
case('noscript_location', noscript)
case('unknown_result', unknown)
