from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.db import models
from django.core.validators import URLValidator

ff = models.URLField().formfield()
v = URLValidator()

case('formfield_validators_newline', lambda: ff.run_validators('http://www.djangoproject.com/\n'))
case('formfield_validators_clean', lambda: ff.run_validators('http://www.djangoproject.com/'))
case('non_string_value', lambda: v(56))
case('unbalanced_bracket_host', lambda: v('http://test[.com'))
case('formfield_to_python_bad_bracket', lambda: ff.to_python('http://test[.com'))
