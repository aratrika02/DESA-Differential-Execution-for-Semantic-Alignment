from desa_obs import case, observe
from datetime import datetime
from django.conf import settings

settings.configure(SECRET_KEY='test-secret', INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.db import connection

class FixedClock(PasswordResetTokenGenerator):
    def _now(self):
        return datetime(2020, 1, 2)

with connection.schema_editor() as schema:
    schema.create_model(User)

def after_change(username, email):
    user = User.objects.create(username=username, email='foo@example.com', password=make_password('testpw', salt='fixed-salt'), date_joined=datetime(2020, 1, 1))
    generator = FixedClock()
    token = generator.make_token(user)
    if email:
        observe('valid_before_replacement', generator.check_token(User.objects.get(pk=user.pk), token))
    user.email = email
    user.save(update_fields=['email'])
    reloaded = User.objects.get(pk=user.pk)
    stale_valid = generator.check_token(reloaded, token)
    if email:
        observe('fresh_token_after_replacement', generator.check_token(reloaded, generator.make_token(reloaded)))
    return stale_valid

case('old_token_after_replacement', lambda: after_change('replace', 'bar@example.com'))
case('old_token_after_clearing', lambda: after_change('clear', ''))
