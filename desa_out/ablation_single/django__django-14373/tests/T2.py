from desa_obs import case, observe
from datetime import date

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, INSTALLED_APPS=[], DATABASES={})

import django

django.setup()

from django.utils.dateformat import DateFormat

case('direct_y_year_1', lambda: DateFormat(date(1, 1, 1)).Y())
case('direct_y_year_99', lambda: DateFormat(date(99, 1, 1)).Y())
