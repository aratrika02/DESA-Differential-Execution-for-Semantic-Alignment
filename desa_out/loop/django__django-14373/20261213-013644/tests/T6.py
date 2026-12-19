from desa_obs import case, observe
from datetime import date, datetime

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})

import django

django.setup()

from django.utils.dateformat import format

case('formatted_year_1000', lambda: format(date(1000, 1, 1), 'Y'))
case('formatted_year_2100', lambda: format(datetime(2100, 10, 25), 'Y'))
