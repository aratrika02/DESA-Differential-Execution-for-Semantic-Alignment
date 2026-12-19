from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.validators import URLValidator

base = 'http://www.djangoproject.com/'
for name, suffix in [('trailing_tab', '\t'), ('trailing_cr', '\r'), ('repeated_lf', '\n\n\n')]:
    case(name, lambda suffix=suffix: URLValidator()(base + suffix))
