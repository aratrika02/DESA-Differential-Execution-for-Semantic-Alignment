from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.validators import URLValidator

case('configured_git', lambda: URLValidator(schemes=['git'])('git://example.com/'))
case('default_git', lambda: URLValidator()('git://example.com/'))
case('configured_git_bad_host', lambda: URLValidator(schemes=['git'])('git://-invalid.com'))
