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
from django.contrib.auth.views import PasswordResetConfirmView
from django.db import connection
from django.test import RequestFactory

NOW = datetime(2020, 7, 1, 12)

def scenario():
    with connection.schema_editor() as editor:
        editor.create_model(User)
    user = User.objects.create(username='alice', email='foo@example.com', password=make_password('initial-password', salt='fixed-test-salt'), date_joined=NOW.replace(tzinfo=timezone.utc))
    form = PasswordResetForm({'email': 'foo@example.com'})
    if not form.is_valid():
        raise AssertionError('Reset form rejected a valid email')
    with patch.object(default_token_generator, '_now', return_value=NOW):
        with patch.object(PasswordResetForm, 'send_mail') as send_mail:
            form.save(domain_override='example.com')
        args = send_mail.call_args[0]
        context = args[2]
        observe('reset_recipient', args[4])
        user.email = 'bar@example.com'
        user.save(update_fields=['email'])
        uid, token = context['uid'], context['token']
        request = RequestFactory().get('/reset/%s/%s/' % (uid, token))
        request.session = {}
        response = PasswordResetConfirmView.as_view()(request, uidb64=uid, token=token)
        context_data = getattr(response, 'context_data', None) or {}
        url = getattr(response, 'url', '')
        return bool(context_data.get('validlink') or url.endswith('/set-password/'))

case('stale_link_admitted', lambda: scenario())
