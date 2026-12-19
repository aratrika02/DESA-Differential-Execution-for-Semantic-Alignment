from desa_obs import case, observe
from datetime import date, datetime

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, INSTALLED_APPS=[], DATABASES={})

import django

django.setup()

from django.template.defaultfilters import date as date_filter

case('filter_early_year', lambda: date_filter(date(999, 1, 2), 'Y'))
case('filter_existing_date', lambda: date_filter(datetime(2005, 12, 29), 'd F Y'))
