from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.exceptions import ValidationError
from django.forms import URLField

def invalid_messages():
    try:
        URLField().clean('http://invalid-.com')
    except ValidationError as exc:
        return exc.messages
    return []

case('form_infers_scheme', lambda: URLField().clean('valid-with-hyphens.com'))
case('form_strips_outer_whitespace', lambda: URLField().clean('http://www.djangoproject.com/\n'))
case('form_invalid_messages', lambda: invalid_messages())
