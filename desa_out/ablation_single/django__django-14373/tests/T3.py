from desa_obs import case, observe
from datetime import datetime

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, INSTALLED_APPS=[], DATABASES={})

import django

django.setup()

from django.utils.dateformat import DateFormat

value = datetime(50, 6, 15, 12, 0)
case('datetime_year', lambda: DateFormat(value).format('Y'))
case('datetime_with_month_day', lambda: DateFormat(value).format('N j, Y'))
