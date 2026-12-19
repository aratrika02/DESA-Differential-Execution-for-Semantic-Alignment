from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

def error_code(value):
    try:
        URLValidator()(value)
    except ValidationError as exc:
        return exc.code
    return None

case('newline_code', lambda: error_code('http://www.djangoproject.com/\n'))
case('malformed_brackets_code', lambda: error_code('http://test[.com'))
case('non_string', lambda: URLValidator()(56))
