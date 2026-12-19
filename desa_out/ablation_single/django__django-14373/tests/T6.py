from desa_obs import case, observe
from datetime import date, datetime

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, INSTALLED_APPS=[], DATABASES={})

import django

django.setup()

from django.utils import dateformat

case('first_four_digit_year', lambda: dateformat.format(date(1000, 1, 1), 'Y'))
case('birthday_year', lambda: dateformat.format(datetime(1979, 7, 8, 22, 0), 'Y'))
case('future_year', lambda: dateformat.format(datetime(2100, 10, 25), 'Y'))
