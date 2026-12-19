from desa_obs import case, observe
from django.utils import datetime_safe

case('safe_date_first_year', lambda: datetime_safe.date(1, 1, 1).strftime('%Y'))
case('safe_datetime_numeric_date', lambda: datetime_safe.datetime(10, 8, 2).strftime('%Y/%m/%d'))
