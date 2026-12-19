from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.forms import URLField

field = URLField()
case('cleaned_trailing_newline', lambda: field.clean('http://www.djangoproject.com/\n'))
case('cleaned_missing_scheme', lambda: field.clean('valid-with-hyphens.com'))
case('malformed_form_url', lambda: field.clean('http://invalid-.com'))
