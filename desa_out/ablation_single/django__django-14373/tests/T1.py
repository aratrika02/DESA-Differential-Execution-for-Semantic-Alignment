from desa_obs import case, observe
from datetime import date

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, INSTALLED_APPS=[], DATABASES={})

import django

django.setup()

from django.utils.dateformat import DateFormat

case('first_year', lambda: DateFormat(date(1, 1, 1)).format('Y'))
case('last_three_digit_year', lambda: DateFormat(date(999, 12, 31)).format('Y'))
