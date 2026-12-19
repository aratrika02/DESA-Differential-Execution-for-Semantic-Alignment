from desa_obs import case, observe
from datetime import timedelta
from django.utils.dateparse import parse_duration


def parts(source):
    value = parse_duration(source)
    if not isinstance(value, timedelta):
        return 'not a timedelta'
    return [value.days, value.seconds, value.microseconds]


case('minutes_seconds', lambda: parts('15:30'))
case('signed_two_components', lambda: parts('15:-30'))
case('negative_hours_only', lambda: parts('-1:15:30'))
case('large_components', lambda: parts('100:200:300'))
