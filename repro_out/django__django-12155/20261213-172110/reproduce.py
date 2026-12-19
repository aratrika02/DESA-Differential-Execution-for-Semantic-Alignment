"""Reproduce: admindocs renders a view docstring whose first line is not empty.

The docstring of a view whose text starts on the first line (instead of after
a newline) is trimmed incorrectly by ``trim_docstring()``: the indentation of
the first line (0) is taken as the common indentation, so the remaining lines
keep their indentation.  ``parse_rst()`` then sees an indented block, which
docutils parses as the content of the ``.. default-role:: cmsreference``
directive, producing:

    Error in "default-role" directive:
    no content permitted.
"""
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={},
    INSTALLED_APPS=[
        'django.contrib.contenttypes',
        'django.contrib.auth',
        'django.contrib.admindocs',
    ],
    ROOT_URLCONF='django.contrib.admindocs.urls',
    TEMPLATES=[{
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'APP_DIRS': True,
    }],
)
django.setup()

from django.contrib.admindocs import utils  # noqa: E402


def test_view(request):
    """test tests something.

    Some more text here.
    """


docstring = test_view.__doc__
print('raw docstring: %r' % docstring)

trimmed = utils.trim_docstring(docstring)
print('trimmed docstring: %r' % trimmed)

title, body, metadata = utils.parse_docstring(docstring)
print('title: %r' % title)
print('body: %r' % body)

rendered_title = utils.parse_rst(title, 'view', 'view:test_view')
print('rendered title: %r' % rendered_title)

rendered_body = utils.parse_rst(body, 'view', 'view:test_view')
print('rendered body: %r' % rendered_body)

if 'no content permitted' in rendered_body:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
