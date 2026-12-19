from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.validators import URLValidator

for name, url in [
    ('clean_dns', 'http://www.djangoproject.com/'),
    ('clean_ipv6', 'http://[::ffff:192.9.5.5]'),
    ('loopback', 'http://127.0.0.1/'),
    ('unicode_domain', 'http://\u272adf.ws/123'),
    ('unicode_label_separator', 'http://example\u3002com/'),
]:
    case(name, lambda url=url: URLValidator()(url))
