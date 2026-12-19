from desa_obs import case, observe
import sys

sys.dont_write_bytecode = True
import django
from django.conf import settings
settings.configure(
    SECRET_KEY='repro-secret-key',
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes'],
    DEFAULT_AUTO_FIELD='django.db.models.AutoField', USE_TZ=True,
)
django.setup()

from django.contrib.auth.forms import UserChangeForm
from django.contrib.auth.models import User

class WithoutPassword(UserChangeForm):
    password = None

    class Meta:
        model = User
        exclude = ['password']

class GroupsOnly(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        fields = ('groups',)

def construct_bound_form():
    GroupsOnly({})

case('has_excluded_password_field', lambda: 'password' in WithoutPassword().fields)
case('construct_bound_groups_only_form', lambda: construct_bound_form())