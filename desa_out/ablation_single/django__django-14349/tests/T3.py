from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.validators import URLValidator

for name, url in [
    ('host_lf', 'http://www.django\nproject.com/'),
    ('path_lf', 'http://www.djangoproject.com/a\nb'),
    ('query_lf', 'http://www.djangoproject.com/?q=\nx'),
    ('fragment_lf', 'http://www.djangoproject.com/#\nx'),
]:
    case(name, lambda url=url: URLValidator()(url))
