from desa_obs import case, observe
from datetime import timedelta
from django.conf import settings

settings.configure(DEBUG=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
import django
django.setup()

from django.db.models import DurationField

def convert_parts(source):
    result = DurationField().to_python(source)
    if isinstance(result, timedelta):
        return [result.days, result.seconds, result.microseconds]
    return 'not a timedelta'

case('model_conversion', lambda: convert_parts('-1:-15:30'))
