from desa_obs import case, observe
import os
import re
import sys
import tempfile
from html import unescape
from urllib.parse import urljoin

sys.dont_write_bytecode = True
tmp = tempfile.TemporaryDirectory()
app_dir = os.path.join(tmp.name, 'repro_app')
os.mkdir(app_dir)
for name, source in {
    '__init__.py': '',
    'models.py': "from django.conf import settings\nfrom django.db import models\nclass Profile(models.Model):\n    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, to_field='username')\n",
    'admin.py': 'from django.contrib import admin\nfrom .models import Profile\nadmin.site.register(Profile)\n',
}.items():
    with open(os.path.join(app_dir, name), 'w') as f:
        f.write(source)
sys.path.append(tmp.name)

import django
from django.conf import settings
settings.configure(
    ALLOWED_HOSTS=['testserver'], SECRET_KEY='repro-secret-key',
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages', 'repro_app'],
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

def follow_password_link():
    User = get_user_model()
    staff = User.objects.create_superuser(username='admin', email='admin@example.com', password='password')
    target = User.objects.create_user(username='targetuser', email='target@example.com', password='password')
    client = Client()
    client.force_login(staff)
    url = reverse('admin:auth_user_change', args=(target.username,)) + '?_to_field=username'
    page = client.get(url)
    observe('change_status', page.status_code)
    href = re.search(r'you can change the password using\s+<a href="([^"]+)"', page.content.decode()).group(1)
    return client.get(urljoin(url, unescape(href)), follow=True).status_code

case('password_status', lambda: follow_password_link())