from desa_obs import case, observe
import sys
import types
from django.conf import settings

settings.configure(SECRET_KEY='repro', ROOT_URLCONF='repro_urls', INSTALLED_APPS=[], MIDDLEWARE=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()

from django.urls import get_resolver

urlconf = types.ModuleType('repro_urls')
urlconf.urlpatterns = []
sys.modules[urlconf.__name__] = urlconf

case('same_resolver', lambda: get_resolver(None) is get_resolver(settings.ROOT_URLCONF))
