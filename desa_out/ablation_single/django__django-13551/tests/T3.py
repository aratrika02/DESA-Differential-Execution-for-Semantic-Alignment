from desa_obs import case, observe
from datetime import datetime
from django.conf import settings

settings.configure(SECRET_KEY='test-secret', INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.hashers import make_password
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.db import connection, models

class AddressUser(AbstractBaseUser):
    username = models.CharField(max_length=255)
    email_address = models.EmailField()
    USERNAME_FIELD = 'username'
    EMAIL_FIELD = 'email_address'

    class Meta:
        app_label = 'auth'

class FixedClock(PasswordResetTokenGenerator):
    def _now(self):
        return datetime(2020, 1, 2)

with connection.schema_editor() as schema:
    schema.create_model(AddressUser)

def custom_change():
    user = AddressUser.objects.create(username='custom', email_address='first@example.com', password=make_password('testpw', salt='fixed-salt'))
    generator = FixedClock()
    token = generator.make_token(user)
    observe('custom_token_before_change', generator.check_token(user, token))
    user.email_address = 'second@example.com'
    user.save(update_fields=['email_address'])
    user.refresh_from_db()
    return generator.check_token(user, token)

case('custom_token_after_change', lambda: custom_change())
