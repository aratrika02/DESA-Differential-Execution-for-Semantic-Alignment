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
    ROOT_URLCONF='firstline_meta_views',
)
django.setup()

from django.contrib.admindocs.urls import urlpatterns as docs_patterns
from django.contrib.admindocs.views import ViewDetailView
from django.test import RequestFactory
from django.urls import path


def meta_view(request):
    """Summary line.

    Body paragraph here.

    some_key: some value
    """


def render_context():
    urlconf = ModuleType('firstline_meta_views')
    meta_view.__module__ = urlconf.__name__
    urlconf.meta_view = meta_view
    urlconf.urlpatterns = [path('meta/', meta_view), *docs_patterns]
    sys.modules[urlconf.__name__] = urlconf
    view = ViewDetailView()
    view.setup(RequestFactory().get('/views/firstline_meta_views.meta_view/'), view='firstline_meta_views.meta_view')
    with patch('django.contrib.admindocs.views.admin.site', SimpleNamespace(each_context=lambda request: {})):
        context = view.get_context_data()
    body = str(context['body'])
    observe('body_html', body)
    observe('body_has_paragraph', bool(re.search(r'<p\b[^>]*>\s*Body paragraph here\.\s*</p>', body)))
    observe('summary_html', str(context['summary']))
    observe('meta_keys', sorted(context['meta'].keys()))


case('view_detail_meta', lambda: render_context())
