from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.validators import URLValidator

validator = URLValidator()
case('unicode_host', lambda: validator('http://\u272adf.ws/123'))
case('idna_label_separator', lambda: validator('http://\u4f8b\u3048\u3002\u30c6\u30b9\u30c8/'))
