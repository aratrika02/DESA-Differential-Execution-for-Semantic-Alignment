from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, USE_I18N=False, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[])
django.setup()

from django.contrib.admin.widgets import AdminURLFieldWidget

def url_valid(value):
    return AdminURLFieldWidget().get_context('name', value, {})['url_valid']

case('admin_newline', lambda: url_valid('http://www.djangoproject.com/\n'))
case('admin_valid', lambda: url_valid('http://example.com'))
case('admin_relative', lambda: url_valid('/not/a/full/url/'))
