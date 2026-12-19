from desa_obs import case, observe
import os
import re
import sys
import tempfile
from html import unescape
from html.parser import HTMLParser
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

class PasswordAction(HTMLParser):
    action = None
    password_action = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form':
            self.action = attrs.get('action') or ''
        elif tag == 'input' and attrs.get('name') == 'password1':
            self.password_action = self.action

    def handle_endtag(self, tag):
        if tag == 'form':
            self.action = None

def submit_linked_form():
    User = get_user_model()
    staff = User.objects.create_superuser(pk=1, username='admin', email='admin@example.com', password='password')
    other = User.objects.create_user(pk=2, username='otheruser', password='password')
    target = User.objects.create_user(pk=3, username=str(other.pk), password='password')
    client = Client()
    client.force_login(staff)
    url = reverse('admin:auth_user_change', args=(target.username,)) + '?_to_field=username'
    page = client.get(url)
    href = re.search(r'you can change the password using\s+<a href="([^"]+)"', page.content.decode()).group(1)
    password_page = client.get(urljoin(url, unescape(href)), follow=True)
    parser = PasswordAction()
    parser.feed(password_page.content.decode())
    assert parser.password_action is not None, 'The linked page has no password form.'
    endpoint = urljoin(password_page.wsgi_request.get_full_path(), parser.password_action)
    new_password = 'new-test-password'
    client.post(endpoint, {'password1': new_password, 'password2': new_password})
    target.refresh_from_db()
    other.refresh_from_db()
    observe('target_accepts_new_password', target.check_password(new_password))
    observe('other_user_accepts_new_password', other.check_password(new_password))

case('submit_linked_form', lambda: submit_linked_form())