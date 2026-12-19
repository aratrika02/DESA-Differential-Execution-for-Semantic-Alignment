from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.validators import URLValidator

validator = URLValidator()
for name, value in [
    ('newline_in_host', 'http://www.django\nproject.com/'),
    ('newline_in_path', 'http://www.djangoproject.com/a\nb'),
    ('newline_in_query', 'http://www.djangoproject.com/?q=\nx'),
    ('newline_in_fragment', 'http://www.djangoproject.com/#\nx'),
]:
    case(name, lambda value=value: validator(value))
