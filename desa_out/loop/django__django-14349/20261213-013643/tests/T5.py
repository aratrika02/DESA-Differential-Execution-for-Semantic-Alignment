from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

validator = URLValidator()

def error_code(value):
    try:
        validator(value)
    except ValidationError as exc:
        return getattr(exc, 'code', None)
    return None

case('newline_error_code', lambda: error_code('http://www.djangoproject.com/\n'))
case('space_error_code', lambda: error_code('http://www.djangoproject.com/ '))
case('junk_error_code', lambda: error_code('http://www.asdasdasdasdsadfm.com.br z'))
