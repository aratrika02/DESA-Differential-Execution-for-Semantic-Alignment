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

from django.contrib.admindocs.utils import parse_docstring, trim_docstring


class Example:
    """
    This __doc__ output is required for testing. I copied this example from
    `admindocs` documentation. (TITLE)

    Display an individual :model:`myapp.MyModel`.

    **Context**

    ``RequestContext``

    ``mymodel``
        An instance of :model:`myapp.MyModel`.

    **Template:**

    :template:`myapp/my_template.html` (DESCRIPTION)

    some_metadata: some data
    """


def parse():
    title, body, metadata = parse_docstring(Example.__doc__)
    observe('title', title)
    observe('body', body)
    observe('metadata', metadata)


case('trim_leading_newline', lambda: observe('trimmed', trim_docstring(Example.__doc__)))
case('parse_leading_newline', lambda: parse())
