from desa_obs import case, observe
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], SECRET_KEY='test-secret-key-for-reproduction', USE_TZ=True, PASSWORD_RESET_TIMEOUT=259200)
django.setup()

from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.test.utils import override_settings

NOW = datetime(2020, 7, 1, 12)

def scenario():
    user = User(pk=1, username='alice', email='foo@example.com', password='fixed-password-field', date_joined=NOW.replace(tzinfo=timezone.utc))
    generator = PasswordResetTokenGenerator()
    with patch.object(generator, '_now', return_value=NOW) as clock:
        token = generator.make_token(user)
        boundary = NOW + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT)
        clock.return_value = boundary
        observe('valid_at_timeout', generator.check_token(user, token))
        clock.return_value = boundary + timedelta(seconds=1)
        observe('valid_one_second_late', generator.check_token(user, token))
        with override_settings(PASSWORD_RESET_TIMEOUT=60):
            clock.return_value = boundary
            return generator.check_token(user, token)

case('valid_with_shorter_timeout', lambda: scenario())
