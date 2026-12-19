from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True
import types

import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth', 'django.contrib.admin'],
    ROOT_URLCONF='desa_tmp_urls2',
    ALLOWED_HOSTS=['*'],
)
django.setup()

from django.test import RequestFactory
from django.urls import re_path
from django.contrib.admindocs import utils as admindocs_utils
from django.contrib.admindocs.views import ViewIndexView

admindocs_utils.docutils_is_available = True


def myview(request):
    pass


mod = types.ModuleType('desa_tmp_urls2')
mod.urlpatterns = [
    re_path(r'^items/(?P<slug>\w+)', myview),
    re_path(r'^tags/(\w+)', myview),
    re_path(r'^c/(?P<a>\w+)/$', myview),
]
sys.modules['desa_tmp_urls2'] = mod

_cache = {}


def urls():
    if 'u' not in _cache:
        req = RequestFactory().get('/')
        req.user = types.SimpleNamespace(
            is_active=True, is_staff=True,
            has_module_perms=lambda app_label: False,
            has_perm=lambda perm: False,
        )
        resp = ViewIndexView.as_view()(req)
        _cache['u'] = [v['url'] for v in resp.context_data['views']]
    return _cache['u']


case('named_trailing_url', lambda: urls()[0])
case('unnamed_trailing_url', lambda: urls()[1])
case('slash_url', lambda: urls()[2])
