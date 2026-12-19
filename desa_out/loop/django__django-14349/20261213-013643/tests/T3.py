from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.validators import URLValidator

validator = URLValidator()
case('trailing_tab', lambda: validator('http://www.djangoproject.com/\t'))
case('trailing_carriage_return', lambda: validator('http://www.djangoproject.com/\r'))
