from desa_obs import case, observe
from django.utils.dateparse import parse_duration


def checked(source):
    return None if parse_duration(source) is None else 'parsed'


case('four_colon_components', lambda: checked('1:2:3:4'))
case('missing_digits', lambda: checked('::'))
case('negative_day_overflow', lambda: checked('-1000000000 00:00:00'))
