from desa_obs import case, observe
from datetime import datetime, timezone
from unittest.mock import patch
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], SECRET_KEY='test-secret-key-for-reproduction', USE_TZ=True, PASSWORD_RESET_TIMEOUT=259200)
django.setup()

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.db import connection

NOW = datetime(2020, 7, 1, 12)

def scenario():
    with connection.schema_editor() as editor:
        editor.create_model(User)
    user = User.objects.create(username='alice', email='foo@example.com', password=make_password('initial-password', salt='fixed-test-salt'), date_joined=NOW.replace(tzinfo=timezone.utc))
    generator = default_token_generator
    with patch.object(generator, '_now', return_value=NOW):
        old_token = generator.make_token(user)
        observe('valid_before_change', generator.check_token(user, old_token))
        user.email = 'bar@example.com'
        user.save(update_fields=['email'])
        reloaded = User.objects.get(pk=user.pk)
        observe('old_token_after_saved_change', generator.check_token(reloaded, old_token))
        return generator.check_token(reloaded, generator.make_token(reloaded))

case('fresh_token_at_new_address', lambda: scenario())
