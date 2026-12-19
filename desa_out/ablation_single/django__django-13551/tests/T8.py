from desa_obs import case, observe
from datetime import datetime
from django.conf import settings

settings.configure(SECRET_KEY='test-secret', DEFAULT_HASHING_ALGORITHM='sha256', INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.test import override_settings

class FixedClock(PasswordResetTokenGenerator):
    def _now(self):
        return datetime(2020, 1, 2)

def legacy_flow():
    user = User(pk=1, username='resetuser', email='foo@example.com', password='stored-password', date_joined=datetime(2020, 1, 1))
    sha256 = FixedClock()
    with override_settings(DEFAULT_HASHING_ALGORITHM='sha1'):
        sha1 = FixedClock()
        token = sha1.make_token(user)
        observe('sha1_token_before_change', sha1.check_token(user, token))
    observe('algorithm_changes_token', token != sha256.make_token(user))
    observe('fallback_before_change', sha256.check_token(user, token))
    user.email = 'bar@example.com'
    with override_settings(DEFAULT_HASHING_ALGORITHM='sha1'):
        observe('sha1_token_after_change', sha1.check_token(user, token))
    return sha256.check_token(user, token)

case('fallback_after_change', lambda: legacy_flow())
