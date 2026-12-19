from desa_obs import case, observe
import re
import sys
from html import unescape
from urllib.parse import urljoin, urlsplit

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
urlpatterns = [path('staff/tools/', admin.site.urls)]
connection.creation.create_test_db(verbosity=0, autoclobber=True)

def follow_pk_link():
    staff = get_user_model().objects.create_superuser(username='admin', email='admin@example.com', password='password')
    client = Client()
    client.force_login(staff)
    change_url = reverse('admin:auth_user_change', args=(staff.pk,))
    canonical = reverse('admin:auth_user_password_change', args=(staff.pk,))
    page = client.get(change_url)
    href = re.search(r'you can change the password using\s+<a href="([^"]+)"', page.content.decode()).group(1)
    destination = urljoin(change_url, unescape(href))
    observe('link_points_to_named_route', urlsplit(destination).path == canonical)
    return client.get(destination, follow=True).status_code

case('password_status', lambda: follow_pk_link())