from desa_obs import case, observe
from datetime import date

from django.conf import settings

settings.configure(USE_TZ=False, USE_I18N=False, LANGUAGE_CODE='en', INSTALLED_APPS=[], DATABASES={})

import django

django.setup()

from django.utils.formats import date_format

case('explicit_year', lambda: date_format(date(1, 1, 2), 'Y'))
case('english_default_date', lambda: date_format(date(999, 1, 2), use_l10n=True))
