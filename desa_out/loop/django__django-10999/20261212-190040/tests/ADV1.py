from desa_obs import case, observe
from datetime import timedelta
from django.conf import settings

settings.configure(DEBUG=False, DATABASES={}, INSTALLED_APPS=[], USE_TZ=True)
import django
django.setup()

from django.forms import DurationField
from django.utils.dateparse import parse_duration


def parts(result):
    if isinstance(result, timedelta):
        return [result.days, result.seconds, result.microseconds]
    return None if result is None else 'not a timedelta'


case('form_to_python_fraction', lambda: parts(DurationField().to_python('-1:-15:-30.5')))
case('parse_fraction', lambda: parts(parse_duration('-1:-15:-30.5')))
case('parse_days_negative_hours', lambda: parts(parse_duration('2 -1:-15:-30')))
case('form_to_python_valid', lambda: parts(DurationField().to_python('10:15:30')))
