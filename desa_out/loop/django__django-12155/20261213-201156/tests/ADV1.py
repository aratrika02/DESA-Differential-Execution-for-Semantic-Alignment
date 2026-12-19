from desa_obs import case, observe
import os
import re
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

tmp = tempfile.mkdtemp()
pkg = os.path.join(tmp, 'fl_app')
os.makedirs(pkg)
with open(os.path.join(pkg, '__init__.py'), 'w') as f:
    f.write('')
with open(os.path.join(pkg, 'models.py'), 'w') as f:
    f.write('''from django.db import models


class Thing(models.Model):
    """Thing summary.

    Thing body text.
    """
    name = models.CharField(max_length=10)

    def describe(self):
        """Describe the thing.

        More about describing.
        """
        return 1
''')
sys.path.insert(0, tmp)

import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth', 'django.contrib.admindocs', 'fl_app'],
    ROOT_URLCONF='django.contrib.admindocs.urls',
)
django.setup()

from django.contrib.admindocs.views import ModelDetailView
from django.test import RequestFactory


def render():
    view = ModelDetailView()
    view.setup(RequestFactory().get('/models/fl_app.thing/'), app_label='fl_app', model_name='thing')
    with patch('django.contrib.admindocs.views.admin.site', SimpleNamespace(each_context=lambda request: {})):
        context = view.get_context_data()
    desc = str(context['description'])
    observe('description_html', desc)
    observe('description_has_paragraph', bool(re.search(r'<p\b[^>]*>\s*Thing body text\.\s*</p>', desc)))
    observe('summary_html', str(context['summary']))
    verbose = ''
    for entry in list(context['fields']) + list(context['methods']):
        if entry['name'] == 'describe':
            verbose = str(entry['verbose'])
    observe('method_verbose', verbose)
    observe('method_has_paragraph', bool(re.search(r'<p\b[^>]*>\s*More about describing\.\s*</p>', verbose)))


case('model_detail', lambda: render())
