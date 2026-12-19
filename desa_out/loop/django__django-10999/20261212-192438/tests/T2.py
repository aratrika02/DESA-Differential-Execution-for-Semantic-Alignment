from desa_obs import case, observe
from datetime import timedelta
from django.utils.dateparse import parse_duration

def parse_parts(source):
    result = parse_duration(source)
    if isinstance(result, timedelta):
        return [result.days, result.seconds, result.microseconds]
    return None if result is None else 'not a timedelta'

case('positive_seconds', lambda: parse_parts('-1:-15:30'))
