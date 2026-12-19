from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.validators import URLValidator

validator = URLValidator()
case('trailing_newline', lambda: validator('http://www.djangoproject.com/\n'))
case('clean_url', lambda: validator('http://www.djangoproject.com/'))
