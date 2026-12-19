from desa_obs import case, observe
from datetime import datetime, timedelta
from django.conf import settings

settings.configure(SECRET_KEY='test-secret', INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator

class FixedClock(PasswordResetTokenGenerator):
    def _now(self):
        return datetime(2020, 1, 2)

login = datetime(2020, 1, 1, 12, 0, 0, 123456)

def check_after(field, value):
    user = User(pk=1, username='resetuser', email='foo@example.com', password=make_password('testpw', salt='first-salt'), last_login=login, date_joined=datetime(2020, 1, 1))
    generator = FixedClock()
    token = generator.make_token(user)
    setattr(user, field, value)
    return generator.check_token(user, token)

case('after_password_rewrite', lambda: check_after('password', make_password('testpw', salt='second-salt')))
case('after_later_login', lambda: check_after('last_login', login + timedelta(seconds=1)))
case('after_login_precision_loss', lambda: check_after('last_login', login.replace(microsecond=0)))
