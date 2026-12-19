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
from django.contrib.auth.views import PasswordResetConfirmView
from django.db import connection
from django.test import RequestFactory
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

NOW = datetime(2020, 7, 1, 12)
STATE = {}

def setup():
    with connection.schema_editor() as editor:
        editor.create_model(User)
    user = User.objects.create(username='alice', email='foo@example.com', password=make_password('initial-password', salt='fixed-test-salt'), date_joined=NOW.replace(tzinfo=timezone.utc))
    STATE['user'] = user
    return True

def visit(path, session, uid, token):
    request = RequestFactory().get(path)
    request.session = session
    return PasswordResetConfirmView.as_view()(request, uidb64=uid, token=token)

def flow():
    user = STATE['user']
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    session = {}
    with patch.object(default_token_generator, '_now', return_value=NOW):
        token = default_token_generator.make_token(user)
        r1 = visit('/reset/%s/%s/' % (uid, token), session, uid, token)
        observe('first_visit_redirects', getattr(r1, 'url', '').endswith('/set-password/'))
        r2 = visit('/reset/%s/set-password/' % uid, session, uid, 'set-password')
        observe('set_password_valid_before_change', bool((getattr(r2, 'context_data', None) or {}).get('validlink')))
        user.email = 'bar@example.com'
        user.save(update_fields=['email'])
        r3 = visit('/reset/%s/set-password/' % uid, session, uid, 'set-password')
        return bool((getattr(r3, 'context_data', None) or {}).get('validlink'))

def bad(token):
    return default_token_generator.check_token(STATE['user'], token)

case('setup', setup)
case('set_password_valid_after_email_change', flow)
case('token_no_dash', lambda: bad('nodashtoken'))
case('token_bad_base36', lambda: bad('!!!-abc'))
