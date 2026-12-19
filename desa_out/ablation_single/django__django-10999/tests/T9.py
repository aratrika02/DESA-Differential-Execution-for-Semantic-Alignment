from desa_obs import case, observe
from datetime import timedelta
from django.conf import settings

settings.configure(DEBUG=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
import django

django.setup()

from django.core.exceptions import ValidationError
from django.forms import DurationField

field = DurationField()


def error_code(source):
    try:
        field.clean(source)
    except ValidationError as error:
        return error.code
    return None


def clean_parts(source):
    value = field.clean(source)
    if not isinstance(value, timedelta):
        return 'not a timedelta'
    return [value.days, value.seconds, value.microseconds]


case('positive_overflow_code', lambda: error_code('1000000000 00:00:00'))
case('negative_overflow_code', lambda: error_code('-1000000000 00:00:00'))
case('day_with_fraction', lambda: clean_parts('1 1:15:30.3'))
case('optional_empty', lambda: DurationField(required=False).clean(''))
