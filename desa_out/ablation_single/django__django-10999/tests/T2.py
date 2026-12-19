from desa_obs import case, observe
from datetime import timedelta
from django.utils.dateparse import parse_duration


def parts(source):
    value = parse_duration(source)
    if value is None:
        return None
    if not isinstance(value, timedelta):
        return 'not a timedelta'
    return [value.days, value.seconds, value.microseconds]


case('negative_minutes_only', lambda: parts('1:-15:30'))
case('negative_hours_and_seconds', lambda: parts('-1:15:-30'))
case('negative_seconds_only', lambda: parts('1:15:-30'))
