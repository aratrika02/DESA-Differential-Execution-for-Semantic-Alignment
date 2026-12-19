from desa_obs import case, observe
from datetime import timedelta
from django.conf import settings

settings.configure(DEBUG=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
import django

django.setup()

from django.db.models import DurationField


def convert(source):
    value = DurationField().to_python(source)
    if not isinstance(value, timedelta):
        return 'not a timedelta'
    return [value.days, value.seconds, value.microseconds]


case('model_all_negative', lambda: convert('-1:-15:-30'))
case('model_positive_seconds', lambda: convert('-1:-15:30'))
case('model_day_and_hour', lambda: convert('1 01:00:00'))
