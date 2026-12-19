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

case('single_line', lambda: observe('single_line_text', trim_docstring('Makes the blog entry live on the site.')))
case('blank_continuation', lambda: observe('blank_continuation_text', trim_docstring('test tests something.\n    ')))
case('empty', lambda: observe('empty_text', trim_docstring('')))
case('whitespace_only', lambda: observe('whitespace_text', trim_docstring(' \n\t ')))
