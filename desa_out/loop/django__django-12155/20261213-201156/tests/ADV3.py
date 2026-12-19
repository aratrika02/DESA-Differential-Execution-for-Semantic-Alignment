from desa_obs import case, observe
import re
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth', 'django.contrib.admindocs'],
    ROOT_URLCONF='firstline_nested_views',
)
django.setup()

from django.contrib.admindocs.urls import urlpatterns as docs_patterns
from django.contrib.admindocs.views import ViewDetailView
from django.http import Http404
from django.test import RequestFactory
from django.urls import path


def nested_view(request):
    """Nested title line.

    Intro text here.

    ``item``
        Nested text.
    """


def single_view(request):
    """Makes the thing live."""


MOD = 'firstline_nested_views'


def setup_urlconf():
    urlconf = ModuleType(MOD)
    nested_view.__module__ = MOD
    single_view.__module__ = MOD
    urlconf.nested_view = nested_view
    urlconf.single_view = single_view
    urlconf.urlpatterns = [path('nested/', nested_view), path('single/', single_view), *docs_patterns]
    sys.modules[MOD] = urlconf


def get_ctx(name):
    view = ViewDetailView()
    view.setup(RequestFactory().get('/views/%s/' % name), view=name)
    with patch('django.contrib.admindocs.views.admin.site', SimpleNamespace(each_context=lambda request: {})):
        return view.get_context_data()


def nested():
    ctx = get_ctx(MOD + '.nested_view')
    body = str(ctx['body'])
    observe('nested_body_html', body)
    observe('nested_has_dl', bool(re.search(r'<dl\b[^>]*>.*?<dt\b[^>]*>.*?item.*?</dt>\s*<dd\b[^>]*>.*?Nested text\..*?</dd>', body, re.S)))
    observe('nested_summary_html', str(ctx['summary']))


def single():
    ctx = get_ctx(MOD + '.single_view')
    observe('single_summary_html', str(ctx['summary']))
    observe('single_body', str(ctx['body']))


def missing():
    try:
        get_ctx(MOD + '.no_such_view')
        observe('missing_is_404', False)
    except Http404:
        observe('missing_is_404', True)


setup_urlconf()
case('nested', nested)
case('single', single)
case('missing', missing)
