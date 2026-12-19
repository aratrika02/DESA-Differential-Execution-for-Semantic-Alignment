from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.db.models import URLField

case('model_newline', lambda: URLField().clean('http://www.djangoproject.com/\n', None))
case('model_clean', lambda: URLField().clean('http://www.djangoproject.com/', None))
