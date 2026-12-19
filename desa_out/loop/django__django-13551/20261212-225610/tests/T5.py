from desa_obs import case, observe
from datetime import datetime, timezone
from unittest.mock import patch
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], SECRET_KEY='test-secret-key-for-reproduction', USE_TZ=True, PASSWORD_RESET_TIMEOUT=259200)
django.setup()

from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.db import connection, models

NOW = datetime(2020, 7, 1, 12)

def round_trip(model, **fields):
    with connection.schema_editor() as editor:
        editor.create_model(model)
    user = model.objects.create(username='alice', password=make_password('initial-password', salt='fixed-test-salt'), **fields)
    generator = PasswordResetTokenGenerator()
    with patch.object(generator, '_now', return_value=NOW):
        return generator.check_token(user, generator.make_token(user))

def no_email_field():
    class NoEmailUser(AbstractBaseUser):
        username = models.CharField(max_length=30, unique=True)
        USERNAME_FIELD = 'username'

        class Meta:
            app_label = 'auth'

    return round_trip(NoEmailUser)

case('blank_email_round_trip', lambda: round_trip(User, email='', date_joined=NOW.replace(tzinfo=timezone.utc)))
case('no_email_field_round_trip', lambda: no_email_field())
