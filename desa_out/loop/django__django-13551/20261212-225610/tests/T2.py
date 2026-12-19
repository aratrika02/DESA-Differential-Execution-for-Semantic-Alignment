from desa_obs import case, observe
from datetime import datetime
from unittest.mock import patch
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], SECRET_KEY='test-secret-key-for-reproduction', USE_TZ=True, PASSWORD_RESET_TIMEOUT=259200)
django.setup()

from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.hashers import make_password
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.db import connection, models

def scenario():
    class AddressUser(AbstractBaseUser):
        username = models.CharField(max_length=30, unique=True)
        email_address = models.EmailField()
        USERNAME_FIELD = 'username'
        EMAIL_FIELD = 'email_address'

        class Meta:
            app_label = 'auth'

    with connection.schema_editor() as editor:
        editor.create_model(AddressUser)
    user = AddressUser.objects.create(username='alice', email_address='foo@example.com', password=make_password('initial-password', salt='fixed-test-salt'))
    generator = PasswordResetTokenGenerator()
    with patch.object(generator, '_now', return_value=datetime(2020, 7, 1, 12)):
        token = generator.make_token(user)
        observe('custom_email_before_change', generator.check_token(user, token))
        user.email_address = 'bar@example.com'
        user.save(update_fields=['email_address'])
        user.refresh_from_db()
        return generator.check_token(user, token)

case('custom_email_after_change', lambda: scenario())
