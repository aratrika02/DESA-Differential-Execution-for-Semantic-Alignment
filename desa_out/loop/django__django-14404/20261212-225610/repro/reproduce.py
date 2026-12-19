"""Reproduce: AdminSite.catch_all_view() ignores FORCE_SCRIPT_NAME.

With FORCE_SCRIPT_NAME='/script', a request for '/admin/some-view' (missing
trailing slash) should be redirected to '/script/admin/some-view/' (i.e.
request.path + '/'), but the catch-all view redirects to
request.path_info + '/', which drops the script name.
"""
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    SECRET_KEY='not-a-secret',
    ALLOWED_HOSTS=['*'],
    ROOT_URLCONF=__name__,
    APPEND_SLASH=True,
    FORCE_SCRIPT_NAME='/script',
    INSTALLED_APPS=[
        'django.contrib.admin',
        'django.contrib.auth',
        'django.contrib.contenttypes',
        'django.contrib.sessions',
        'django.contrib.messages',
    ],
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        },
    },
    MIDDLEWARE=[],
    TEMPLATES=[
        {
            'BACKEND': 'django.template.backends.django.DjangoTemplates',
            'DIRS': [],
            'APP_DIRS': True,
            'OPTIONS': {
                'context_processors': [
                    'django.template.context_processors.request',
                    'django.contrib.auth.context_processors.auth',
                    'django.contrib.messages.context_processors.messages',
                ],
            },
        },
    ],
    USE_TZ=True,
)
django.setup()

from django.contrib.admin import AdminSite  # noqa: E402
from django.http import HttpResponse  # noqa: E402
from django.test import Client  # noqa: E402
from django.urls import path  # noqa: E402


class PermissiveAdminSite(AdminSite):
    """Admin site that lets every request through (no DB/user needed)."""

    def has_permission(self, request):
        return True


site = PermissiveAdminSite(name='admin')


def some_view(request):
    return HttpResponse('ok')


# The target of the APPEND_SLASH redirect: a normal view without
# should_append_slash=False, mounted under the admin prefix.
urlpatterns = [
    path('admin/some-view/', some_view),
    path('admin/', site.urls),
]


client = Client()
response = client.get('/admin/some-view')

print('request.path      =', response.wsgi_request.path)
print('request.path_info =', response.wsgi_request.path_info)
print('status_code       =', response.status_code)
location = response.get('Location')
print('Location          =', location)

expected = '/script/admin/some-view/'
if response.status_code == 301 and location != expected:
    print('Expected Location =', expected)
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
