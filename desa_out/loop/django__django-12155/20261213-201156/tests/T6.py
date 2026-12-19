from desa_obs import case, observe
import re

import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth', 'django.contrib.admindocs'],
    ROOT_URLCONF='django.contrib.admindocs.urls',
)
django.setup()

from django.contrib.admindocs.utils import parse_docstring, parse_rst


def my_view(request, slug):
    """
    Display an individual :model:`myapp.MyModel`.

    **Context**

    ``mymodel``
        An instance of :model:`myapp.MyModel`.

    **Template:**

    :template:`myapp/my_template.html`
    """


def render():
    _, body, _ = parse_docstring(my_view.__doc__)
    html = str(parse_rst(body, 'view', 'view:my_view'))
    observe('description_html', html)
    pattern = r'<dl\b[^>]*>.*?<dt\b[^>]*>.*?mymodel.*?</dt>\s*<dd\b[^>]*>.*?An instance of.*?</dd>.*?</dl>'
    observe('has_definition', bool(re.search(pattern, html, re.S)))


case('render_documented_view', lambda: render())
