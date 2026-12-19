from desa_obs import case, observe
from datetime import datetime, timezone
from unittest.mock import patch
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], SECRET_KEY='test-secret-key-for-reproduction', USE_TZ=True, PASSWORD_RESET_TIMEOUT=259200)
django.setup()

from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import PasswordResetView
from django.db import connection
from django.test import RequestFactory

NOW = datetime(2020, 7, 1, 12)

def scenario():
    with connection.schema_editor() as editor:
        editor.create_model(User)
    user = User.objects.create(username='alice', email='foo@example.com', password=make_password('initial-password', salt='fixed-test-salt'), date_joined=NOW.replace(tzinfo=timezone.utc))
    gen = default_token_generator
    request = RequestFactory().post('/password_reset/', {'email': 'foo@example.com'}, SERVER_NAME='localhost')
    request._dont_enforce_csrf_checks = True
    with patch.object(gen, '_now', return_value=NOW):
        with patch.object(PasswordResetForm, 'send_mail') as send_mail:
            response = PasswordResetView.as_view(success_url='/done/')(request)
        observe('view_redirects', response.status_code)
        token = send_mail.call_args[0][2]['token']
        observe('view_token_valid_before_change', gen.check_token(user, token))
        user.email = 'bar@example.com'
        user.save(update_fields=['email'])
        observe('view_token_valid_after_email_change', gen.check_token(User.objects.get(pk=user.pk), token))
        fresh = User.objects.get(pk=user.pk)
        token2 = gen.make_token(fresh)
        fresh.set_password('another-password')
        fresh.save()
        return gen.check_token(User.objects.get(pk=user.pk), token2)

case('token_valid_after_set_password', scenario)
