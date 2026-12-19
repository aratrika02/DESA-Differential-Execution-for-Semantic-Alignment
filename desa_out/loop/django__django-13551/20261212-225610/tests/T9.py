from desa_obs import case, observe
from datetime import datetime, timezone
from unittest.mock import patch
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], SECRET_KEY='test-secret-key-for-reproduction', USE_TZ=True, PASSWORD_RESET_TIMEOUT=259200, DEFAULT_HASHING_ALGORITHM='sha256')
django.setup()

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.db import connection
from django.test.utils import override_settings

NOW = datetime(2020, 7, 1, 12)

def scenario():
    with connection.schema_editor() as editor:
        editor.create_model(User)
    user = User.objects.create(username='alice', email='foo@example.com', password=make_password('initial-password', salt='fixed-test-salt'), date_joined=NOW.replace(tzinfo=timezone.utc))
    with patch.object(PasswordResetTokenGenerator, '_now', return_value=NOW):
        with override_settings(DEFAULT_HASHING_ALGORITHM='sha1'):
            token = PasswordResetTokenGenerator().make_token(user)
        generator = PasswordResetTokenGenerator()
        observe('sha1_valid_with_sha256_default', generator.check_token(user, token))
        user.email = 'bar@example.com'
        user.save(update_fields=['email'])
        user.refresh_from_db()
        return generator.check_token(user, token)

case('sha1_valid_after_email_change', lambda: scenario())
