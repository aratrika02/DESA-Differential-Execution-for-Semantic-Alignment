from desa_obs import case, observe
from datetime import datetime

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})

import django

django.setup()

from django.utils import dateformat, datetime_safe

case('rfc2822_year_5', lambda: dateformat.format(datetime(5, 1, 1), 'r'))
case('year_with_escape_and_text', lambda: dateformat.format(datetime(42, 3, 4), r'\y\e\a\r Y\!'))
case('datetime_safe_strftime', lambda: datetime_safe.date(10, 8, 2).strftime('%Y/%m/%d'))
