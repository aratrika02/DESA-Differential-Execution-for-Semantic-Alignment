from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth', 'django.contrib.admindocs'],
    ROOT_URLCONF='django.contrib.admindocs.urls',
)
django.setup()

from docutils.core import publish_parts
from django.contrib.admindocs.utils import parse_rst


def render():
    observe('view_html', str(parse_rst('`title`', 'view')))
    observe('model_html', str(parse_rst('`title`', 'model')))
    parts = publish_parts(source='reST, `interpreted text`, default role.', writer_name='html4css1')
    observe('plain_docutils_html', str(parts['fragment']))


case('render_roles', lambda: render())
