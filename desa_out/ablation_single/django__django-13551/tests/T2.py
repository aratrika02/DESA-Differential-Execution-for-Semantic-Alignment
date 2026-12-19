from desa_obs import case, observe
from datetime import datetime
from unittest.mock import patch
from django.conf import settings

settings.configure(SECRET_KEY='test-secret', INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import PasswordResetConfirmView
from django.db import connection
from django.test import RequestFactory

class CaptureDelivery(PasswordResetForm):
    def send_mail(self, subject_template_name, email_template_name, context, from_email, to_email, **kwargs):
        self.delivery = (to_email, context['uid'], context['token'])

with connection.schema_editor() as schema:
    schema.create_model(User)

factory = RequestFactory()
confirm = PasswordResetConfirmView.as_view()

def visit(uid, segment, session):
    request = factory.get('/reset/%s/%s/' % (uid, segment))
    request.session = session
    return confirm(request, uidb64=uid, token=segment)

def offers_form(response):
    return (getattr(response, 'context_data', None) or {}).get('form') is not None

def open_link(uid, token, session):
    response = visit(uid, token, session)
    if response.has_header('Location'):
        segment = response['Location'].rstrip('/').rsplit('/', 1)[-1]
        response = visit(uid, segment, session)
    return offers_form(response)

def reset_flow():
    user = User.objects.create(username='resetuser', email='foo@example.com', password=make_password('testpw', salt='fixed-salt'), date_joined=datetime(2020, 1, 1))
    with patch.object(default_token_generator, '_now', return_value=datetime(2020, 1, 2)):
        form = CaptureDelivery({'email': user.email})
        if not form.is_valid():
            raise ValueError('Reset request did not validate')
        form.save(domain_override='example.com')
        recipient, uid, token = form.delivery
        observe('delivery_address', recipient)
        staged_session = {}
        observe('unchanged_link_offers_form', open_link(uid, token, staged_session))
        user.email = 'bar@example.com'
        user.save(update_fields=['email'])
        observe('stale_link_offers_form', open_link(uid, token, {}))
        return offers_form(visit(uid, PasswordResetConfirmView.reset_url_token, staged_session))

case('staged_link_offers_form_after_change', lambda: reset_flow())
