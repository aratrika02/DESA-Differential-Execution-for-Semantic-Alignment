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

from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserChangeForm

def construct_with_unsaved_user():
    UserChangeForm(instance=get_user_model()(username='unsaved'))

case('default_username_autocapitalize', lambda: UserChangeForm().fields['username'].widget.attrs.get('autocapitalize'))
case('construct_with_unsaved_user', lambda: construct_with_unsaved_user())