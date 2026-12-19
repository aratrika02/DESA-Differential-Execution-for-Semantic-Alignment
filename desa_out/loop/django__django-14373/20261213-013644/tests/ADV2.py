from desa_obs import case, observe
from datetime import date

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})

import django

django.setup()

from django.utils import dateformat

case('y_month_day', lambda: dateformat.format(date(5, 3, 4), 'Y-m-d'))
case('y_leap', lambda: dateformat.format(date(4, 3, 4), 'Y L'))
case('y_yday_tdays', lambda: dateformat.format(date(5, 3, 4), 'Y z t'))
case('date_with_time_spec', lambda: dateformat.format(date(5, 1, 1), 'Y H'))
