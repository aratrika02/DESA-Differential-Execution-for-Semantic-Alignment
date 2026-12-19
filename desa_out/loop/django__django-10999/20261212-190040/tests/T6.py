from desa_obs import case, observe
from datetime import timedelta
from django.utils.dateparse import parse_duration

case('minutes_seconds', lambda: parse_duration('15:30') == timedelta(minutes=15, seconds=30))
case('negative_minutes_seconds', lambda: parse_duration('-15:30') == timedelta(minutes=-15, seconds=30))
case('negative_hours_only', lambda: parse_duration('-1:15:30') == timedelta(hours=-1, minutes=15, seconds=30))
case('positive_clock', lambda: parse_duration('10:15:30') == timedelta(hours=10, minutes=15, seconds=30))
