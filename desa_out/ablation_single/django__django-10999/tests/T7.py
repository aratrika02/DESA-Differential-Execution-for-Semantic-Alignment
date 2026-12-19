from desa_obs import case, observe
from datetime import timedelta
from django.utils.dateparse import parse_duration
from django.utils.duration import duration_string


def parts(source):
    value = parse_duration(source)
    if not isinstance(value, timedelta):
        return 'not a timedelta'
    return [value.days, value.seconds, value.microseconds]


case('negative_roundtrip', lambda: parts(duration_string(timedelta(days=-1, hours=1, minutes=3, seconds=5))))
case('microsecond_roundtrip', lambda: parts(duration_string(timedelta(hours=1, minutes=3, seconds=5, microseconds=12345))))
case('negative_fraction', lambda: parts('-30.1'))
