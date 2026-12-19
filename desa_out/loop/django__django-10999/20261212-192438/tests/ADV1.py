from desa_obs import case, observe
from datetime import timedelta
from django.conf import settings

settings.configure(DEBUG=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
import django
django.setup()

from django.forms import DurationField as FormDuration
from django.db.models import DurationField as ModelDuration


def parts(result):
    if isinstance(result, timedelta):
        return [result.days, result.seconds, result.microseconds]
    return None if result is None else 'not a timedelta'


f = FormDuration()
m = ModelDuration()

case('form_direct', lambda: parts(f.to_python('-1:-15:-30')))
case('form_fraction', lambda: parts(f.to_python('-1:-15:-30.5')))
case('model_direct', lambda: parts(m.to_python('-1:-15:-30')))
case('form_empty', lambda: parts(f.to_python('')))
case('form_timedelta', lambda: parts(f.to_python(timedelta(hours=1))))
case('model_none', lambda: parts(m.to_python(None)))
case('model_timedelta', lambda: parts(m.to_python(timedelta(hours=1))))
case('form_garbage', lambda: parts(f.to_python('1:2:3:4')))
