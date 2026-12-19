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

from django.contrib.admindocs.utils import parse_docstring


def test_view(request):
    """test tests something.

    Some more text here.
    """


def parse():
    title, body, _ = parse_docstring(test_view.__doc__)
    observe('title', title)
    observe('body', body)


case('parse_inline_view_docstring', lambda: parse())
