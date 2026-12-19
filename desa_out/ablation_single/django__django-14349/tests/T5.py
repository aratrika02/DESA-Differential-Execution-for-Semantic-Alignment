from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.core.validators import URLValidator

for scheme in ('https', 'ftp', 'ftps', 'git'):
    case('default_' + scheme, lambda scheme=scheme: URLValidator()(scheme + '://example.com/'))
case('custom_git', lambda: URLValidator(schemes=['git'])('git://example.com/'))
case('custom_git_ssh', lambda: URLValidator(schemes=['git+ssh'])('git+ssh://git@github.com/example/hg-git.git'))
