import sys
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={}, INSTALLED_APPS=[])
django.setup()

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

print('Python version:', sys.version.split()[0])

CASES = [
    'http://www.djangoproject.com/\n',
    'http://[::ffff:192.9.5.5]\n',
]

failures = []
for value in CASES:
    validator = URLValidator()
    try:
        validator(value)
    except ValidationError as exc:
        print('OK  ValidationError raised for %r: %s' % (value, exc.messages))
    else:
        print('BUG no ValidationError raised for %r' % value)
        failures.append(value)

if failures:
    print('URLValidator accepted %d URL(s) with a trailing newline that it '
          'must reject: %r' % (len(failures), failures))
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
