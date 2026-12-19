from desa_obs import case, observe
from datetime import timedelta
from django.utils.dateparse import parse_duration

case('iso8601', lambda: parse_duration('P4DT1H15M20S') == timedelta(days=4, hours=1, minutes=15, seconds=20))
case('postgresql', lambda: parse_duration('3 days 04:05:06') == timedelta(days=3, hours=4, minutes=5, seconds=6))
