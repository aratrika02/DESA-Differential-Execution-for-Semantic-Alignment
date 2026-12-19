from desa_obs import case, observe
from datetime import datetime

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})

import django

django.setup()

from django.utils.dateformat import format

case('short_year_4', lambda: format(datetime(4, 9, 8, 5, 0), 'y'))
case('short_year_476', lambda: format(datetime(476, 9, 8, 5, 0), 'y'))
