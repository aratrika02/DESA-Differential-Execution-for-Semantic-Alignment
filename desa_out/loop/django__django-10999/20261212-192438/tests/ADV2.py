from desa_obs import case, observe
from datetime import timedelta
from django.conf import settings

settings.configure(DEBUG=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
import django
django.setup()

from django.db.models import DurationField


def parts(result):
    if isinstance(result, timedelta):
        return [result.days, result.seconds, result.microseconds]
    return None if result is None else 'not a timedelta'


m = DurationField()

case('model_clean_neg', lambda: parts(m.clean('-1:-15:-30', None)))
case('model_clean_days_pos', lambda: parts(m.clean('1 -1:-15:-30', None)))
case('model_clean_days_neg', lambda: parts(m.clean('-1 -1:-15:-30', None)))
case('model_clean_pos', lambda: parts(m.clean('1:15:30', None)))
case('model_clean_garbage', lambda: parts(m.clean('1:2:3:4', None)))
