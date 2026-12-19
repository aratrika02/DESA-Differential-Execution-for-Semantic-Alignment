from desa_obs import case, observe
from datetime import date

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})

import django

django.setup()

from django.utils.dateformat import DateFormat

case('formatted_year_1', lambda: DateFormat(date(1, 1, 1)).format('Y'))
case('formatted_year_999', lambda: DateFormat(date(999, 12, 31)).format('Y'))
