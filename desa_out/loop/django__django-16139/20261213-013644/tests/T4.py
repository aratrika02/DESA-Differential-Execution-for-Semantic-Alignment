from desa_obs import case, observe
import sys

sys.dont_write_bytecode = True
import django
from django.conf import settings
settings.configure(
    ALLOWED_HOSTS=['testserver'], SECRET_KEY='repro-secret-key',
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages'],
    ROOT_URLCONF=__name__,
    MIDDLEWARE=['django.contrib.sessions.middleware.SessionMiddleware', 'django.contrib.auth.middleware.AuthenticationMiddleware', 'django.contrib.messages.middleware.MessageMiddleware'],
    TEMPLATES=[{'BACKEND': 'django.template.backends.django.DjangoTemplates', 'APP_DIRS': True, 'OPTIONS': {'context_processors': ['django.template.context_processors.request', 'django.contrib.auth.context_processors.auth', 'django.contrib.messages.context_processors.messages']}}],
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
    DEFAULT_AUTO_FIELD='django.db.models.AutoField', USE_TZ=True,
)
django.setup()

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client
from django.urls import path, reverse
urlpatterns = [path('admin/', admin.site.urls)]
connection.creation.create_test_db(verbosity=0, autoclobber=True)

def get_invalid_password_page():
    staff = get_user_model().objects.create_superuser(username='admin', email='admin@example.com', password='password')
    client = Client()
    client.force_login(staff)
    url = reverse('admin:auth_user_password_change', args=('foobar',))
    return client.get(url).status_code

case('invalid_password_status', lambda: get_invalid_password_page())