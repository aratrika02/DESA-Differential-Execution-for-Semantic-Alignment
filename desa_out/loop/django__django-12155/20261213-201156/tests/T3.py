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

from django.contrib.admindocs.utils import trim_docstring


def documented_view(request):
    """Display an individual :model:`myapp.MyModel`.

    **Context**

    ``mymodel``
        An instance of :model:`myapp.MyModel`.
    """


case('trim_nested_inline_docstring', lambda: observe('trimmed', trim_docstring(documented_view.__doc__)))
