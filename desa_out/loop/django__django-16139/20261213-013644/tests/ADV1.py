from desa_obs import case, observe
import re
import sys
from html import unescape
from urllib.parse import urljoin, urlsplit

sys.dont_write_bytecode = True
import django
from django.conf import settings
settings.configure(
    SECRET_KEY='k',
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes'],
    DEFAULT_AUTO_FIELD='django.db.models.AutoField', USE_TZ=True,
)
django.setup()

from django.db import connection
from django.contrib.auth.models import User
from django.contrib.auth.forms import UserChangeForm
connection.creation.create_test_db(verbosity=0, autoclobber=True)

user = User.objects.create_user(pk=7, username='targetuser', password='pw')

def link_path(base):
    form = UserChangeForm(instance=User.objects.get(pk=7))
    href = re.search(r'<a href="([^"]*)">', str(form.fields['password'].help_text)).group(1)
    return urlsplit(urljoin(base, unescape(href))).path

case('to_field_resolved', lambda: link_path('/admin/auth/user/targetuser/change/?_to_field=username'))
case('pk_resolved', lambda: link_path('/admin/auth/user/7/change/'))
case('no_instance', lambda: str(UserChangeForm().fields['password'].help_text) != '')
