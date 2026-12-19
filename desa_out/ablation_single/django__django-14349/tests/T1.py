from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.validators import URLValidator

case('dns_newline', lambda: URLValidator()('http://www.djangoproject.com/\n'))
case('ipv6_newline', lambda: URLValidator()('http://[::ffff:192.9.5.5]\n'))
