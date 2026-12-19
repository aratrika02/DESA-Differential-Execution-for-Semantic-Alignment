from desa_obs import case, observe
from datetime import timedelta
from django.conf import settings

settings.configure(DEBUG=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
import django

django.setup()

from django.forms import DurationField


def parts(value):
    if not isinstance(value, timedelta):
        return 'not a timedelta'
    return [value.days, value.seconds, value.microseconds]


field = DurationField()
case('form_conversion', lambda: parts(field.to_python('-1:-15:-30')))
case('form_clean', lambda: parts(field.clean('-1:-15:-30')))
