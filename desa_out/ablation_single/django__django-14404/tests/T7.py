from desa_obs import case, observe
from urllib.parse import parse_qs, urlsplit
import django
from django.conf import settings

settings.configure(
    SECRET_KEY='not-a-secret', ALLOWED_HOSTS=['*'], ROOT_URLCONF=__name__,
    APPEND_SLASH=True, FORCE_SCRIPT_NAME='/script',
    INSTALLED_APPS=['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages'],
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

site = DenyingAdminSite(name='denying')
urlpatterns = [path('denying/some-view/', lambda request: HttpResponse('ok')), path('denying/', site.urls)]
client = Client()

def login_redirect(url):
    response = client.get(url)
    location = urlsplit(response.get('Location', ''))
    return [response.status_code, location.path, parse_qs(location.query).get('next')]

case('known_missing_slash', lambda: login_redirect('/denying/some-view'))
case('unknown_path', lambda: login_redirect('/denying/unknown/'))
