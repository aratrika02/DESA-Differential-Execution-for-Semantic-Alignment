from desa_obs import case, observe
from datetime import timedelta
from django.utils.dateparse import parse_duration

case('negative_day_short_clock', lambda: parse_duration('-4 15:30') == timedelta(days=-4, minutes=15, seconds=30))
case('negative_day_fractional_clock', lambda: parse_duration('-1 1:15:30.3') == timedelta(days=-1, hours=1, minutes=15, seconds=30, milliseconds=300))
case('negative_fractional_seconds', lambda: parse_duration('-30.1') == timedelta(seconds=-30, milliseconds=-100))
