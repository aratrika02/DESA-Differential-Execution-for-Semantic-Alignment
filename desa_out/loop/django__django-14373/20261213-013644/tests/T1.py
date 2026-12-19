from desa_obs import case, observe
from datetime import date

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})

import django

django.setup()

from django.utils.dateformat import DateFormat

case('direct_year_1', lambda: DateFormat(date(1, 1, 1)).Y())
case('direct_year_99', lambda: DateFormat(date(99, 1, 1)).Y())
