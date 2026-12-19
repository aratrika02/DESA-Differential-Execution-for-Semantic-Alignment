from desa_obs import case, observe
from datetime import datetime

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, INSTALLED_APPS=[], DATABASES={})

import django

django.setup()

from django.utils import dateformat

for year in (476, 42, 4, 1000):
    case('short_year_%d' % year, lambda year=year: dateformat.format(datetime(year, 9, 8, 5, 0), 'y'))
