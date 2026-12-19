from desa_obs import case, observe
from datetime import datetime
from django.conf import settings

settings.configure(SECRET_KEY='test-secret', INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.db import models

class NoEmailUser(AbstractBaseUser):
    username = models.CharField(max_length=255)
    USERNAME_FIELD = 'username'

    class Meta:
        app_label = 'auth'

class FixedClock(PasswordResetTokenGenerator):
    def _now(self):
        return datetime(2020, 1, 2)

def roundtrip(user):
    generator = FixedClock()
    return generator.check_token(user, generator.make_token(user))

case('no_email_field_roundtrip', lambda: roundtrip(NoEmailUser(pk=1, username='noemail', password='stored-password')))
case('blank_email_roundtrip', lambda: roundtrip(User(pk=2, username='blank', email='', password='stored-password', date_joined=datetime(2020, 1, 1))))
