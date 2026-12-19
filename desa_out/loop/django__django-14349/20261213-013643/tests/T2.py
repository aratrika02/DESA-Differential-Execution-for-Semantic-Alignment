from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.validators import URLValidator

validator = URLValidator()
case('ipv6_trailing_newline', lambda: validator('http://[::ffff:192.9.5.5]\n'))
case('ipv6_clean', lambda: validator('http://[::ffff:192.9.5.5]'))
