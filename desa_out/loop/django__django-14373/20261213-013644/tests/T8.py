from desa_obs import case, observe
from datetime import datetime

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})

import django

django.setup()

from django.template.defaultfilters import date as date_filter

case('filter_full_date', lambda: date_filter(datetime(2005, 12, 29), 'd F Y'))
