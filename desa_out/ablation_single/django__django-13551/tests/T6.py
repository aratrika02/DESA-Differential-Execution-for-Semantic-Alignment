from desa_obs import case, observe
from datetime import datetime, timedelta
from django.conf import settings

settings.configure(SECRET_KEY='test-secret', PASSWORD_RESET_TIMEOUT=60, INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.test import override_settings

class Clock(PasswordResetTokenGenerator):
    def __init__(self, now):
        super().__init__()
        self.now = now

    def _now(self):
        return self.now

def check_after(seconds, shorter_timeout=None):
    start = datetime(2020, 1, 2)
    user = User(pk=1, username='resetuser', email='foo@example.com', password='stored-password', date_joined=datetime(2020, 1, 1))
    token = Clock(start).make_token(user)
    verifier = Clock(start + timedelta(seconds=seconds))
    if shorter_timeout is None:
        return verifier.check_token(user, token)
    with override_settings(PASSWORD_RESET_TIMEOUT=shorter_timeout):
        return verifier.check_token(user, token)

case('at_timeout', lambda: check_after(60))
case('past_timeout', lambda: check_after(61))
case('past_shorter_override', lambda: check_after(11, 10))
