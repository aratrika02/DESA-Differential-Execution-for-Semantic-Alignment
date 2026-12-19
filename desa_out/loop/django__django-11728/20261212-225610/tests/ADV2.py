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
    ROOT_URLCONF='desa_tmp_urls',
    ALLOWED_HOSTS=['*'],
)
django.setup()

from django.test import RequestFactory
from django.urls import re_path
from django.contrib.admindocs.views import ViewIndexView


def myview(request):
    pass


mod = types.ModuleType('desa_tmp_urls')
mod.urlpatterns = [
    re_path(r'entries/(?P<pk>[^/.]+)/relationships/(?P<related_field>\w+)', myview),
    re_path(r'^a/(\w+)', myview),
    re_path(r'^b/(?P<x>\w+)/$', myview),
]
sys.modules['desa_tmp_urls'] = mod

_cache = {}


def urls():
    if 'u' not in _cache:
        req = RequestFactory().get('/')
        req.user = types.SimpleNamespace(
            is_active=True, is_staff=True,
            has_module_perms=lambda app_label: False,
            has_perm=lambda perm: False,
        )
        view = ViewIndexView()
        view.request = req
        view.args = ()
        view.kwargs = {}
        ctx = view.get_context_data()
        _cache['u'] = [v['url'] for v in ctx['views']]
    return _cache['u']


case('named_trailing_url', lambda: urls()[0])
case('unnamed_trailing_url', lambda: urls()[1])
case('slash_url', lambda: urls()[2])
