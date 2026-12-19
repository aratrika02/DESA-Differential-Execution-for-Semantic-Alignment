from desa_obs import case, observe
from django.conf import settings

settings.configure(DEBUG=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
import django
django.setup()

from django.core.exceptions import ValidationError
from django.forms import DurationField
from django.utils.dateparse import parse_duration

source = '-1000000000 00:00:00'

def clean(value):
    try:
        return DurationField().clean(value)
    except ValidationError as exc:
        observe('form_error_code', exc.code)
        raise

case('parser_overflow', lambda: parse_duration(source))
case('form_overflow', lambda: clean(source))
