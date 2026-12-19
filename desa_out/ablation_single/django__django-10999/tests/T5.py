from desa_obs import case, observe
from datetime import timedelta
from django.utils.dateparse import parse_duration


def parts(source):
    value = parse_duration(source)
    if not isinstance(value, timedelta):
        return 'not a timedelta'
    return [value.days, value.seconds, value.microseconds]


case('django_format', lambda: parts('4 1:15:20'))
case('iso_format', lambda: parts('P4DT1H15M20S'))
case('postgres_format', lambda: parts('3 days 04:05:06'))
case('postgres_negative_time', lambda: parts('1 day -0:00:01'))
