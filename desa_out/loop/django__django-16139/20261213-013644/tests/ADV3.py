from desa_obs import case, observe
import os
import re
import sys
import tempfile
from html import unescape
from urllib.parse import urljoin, urlsplit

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
    ALLOWED_HOSTS=['testserver'], SECRET_KEY='k',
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
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import RequestFactory
from django.urls import path, resolve
urlpatterns = [path('admin/', admin.site.urls)]
call_command('migrate', verbosity=0, interactive=False)

staff = User.objects.create_superuser(pk=1, username='admin', email='a@example.com', password='pw')
target = User.objects.create_user(pk=2, username='targetuser', password='pw')
ua = admin.site._registry[User]
rf = RequestFactory()

def make(url):
    r = rf.get(url)
    r.user = staff
    return r

def follow(base, object_id):
    req = make(base)
    resp = ua.change_view(req, object_id)
    form = resp.context_data['adminform'].form
    href = re.search(r'<a href="([^"]*)">', str(form.fields['password'].help_text)).group(1)
    link_path = urlsplit(urljoin(base, unescape(href))).path
    m = resolve(link_path)
    resp2 = m.func(make(link_path), *m.args, **m.kwargs)
    return resp2.status_code

case('follow_to_field_link_status', lambda: follow('/admin/auth/user/targetuser/change/?_to_field=username', 'targetuser'))
case('follow_pk_link_status', lambda: follow('/admin/auth/user/2/change/', '2'))
case('direct_password_view_pk', lambda: ua.user_change_password(make('/admin/auth/user/2/password/'), '2').status_code)
case('direct_password_view_username', lambda: ua.user_change_password(make('/admin/auth/user/targetuser/password/'), 'targetuser').status_code)
case('get_object_to_field', lambda: ua.get_object(make('/x/'), 'targetuser', 'username').username)
case('get_object_pk_lookup_by_username', lambda: ua.get_object(make('/x/'), 'targetuser'))
case('has_password_route', lambda: 'auth_user_password_change' in [getattr(u, 'name', None) for u in ua.get_urls()])
