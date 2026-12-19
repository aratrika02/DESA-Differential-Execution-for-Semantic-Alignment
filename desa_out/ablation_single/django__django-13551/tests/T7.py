from desa_obs import case, observe
from datetime import datetime
from django.conf import settings

settings.configure(SECRET_KEY='test-secret', INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator

class FixedClock(PasswordResetTokenGenerator):
    def _now(self):
        return datetime(2020, 1, 2)

user = User(pk=1, username='resetuser', email='foo@example.com', password='stored-password', date_joined=datetime(2020, 1, 1))
default = FixedClock()
custom = FixedClock()
custom.secret = 'different-test-secret'

def check_tampered():
    token = default.make_token(user)
    modified = token[:-1] + ('1' if token[-1] == '0' else '0')
    return default.check_token(user, modified)

case('missing_user', lambda: default.check_token(None, default.make_token(user)))
case('missing_token', lambda: default.check_token(user, None))
case('malformed_token', lambda: default.check_token(user, 'not-a-token'))
case('tampered_token', lambda: check_tampered())
case('matching_custom_secret', lambda: custom.check_token(user, custom.make_token(user)))
case('wrong_secret', lambda: default.check_token(user, custom.make_token(user)))
