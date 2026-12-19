import os
import sys
import tempfile

import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={},
    INSTALLED_APPS=[],
    TEMPLATES=[{
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': False,
        'OPTIONS': {},
    }],
)
django.setup()

from django.template import Context, Engine, TemplateSyntaxError  # noqa: E402

# Create a template tag library module outside the repository.
tmpdir = tempfile.mkdtemp()
module_path = os.path.join(tmpdir, 'kwonly_tags.py')
with open(module_path, 'w') as f:
    f.write(
        "from django import template\n"
        "register = template.Library()\n"
        "\n"
        "@register.simple_tag\n"
        "def hello(*, greeting='hello'):\n"
        "    return f'{greeting} world'\n"
        "\n"
        "@register.simple_tag\n"
        "def hi(*, greeting):\n"
        "    return f'{greeting} world'\n"
    )
sys.path.insert(0, tmpdir)

engine = Engine(libraries={'kwonly': 'kwonly_tags'})

failures = []

# Case 1: keyword-only argument with a default value.
source1 = "{% load kwonly %}{% hello greeting='hi' %}"
try:
    template = engine.from_string(source1)
    result = template.render(Context())
except TemplateSyntaxError as exc:
    print('Case 1 (%s) raised TemplateSyntaxError: %s' % (source1, exc))
    failures.append(exc)
else:
    print('Case 1 (%s) rendered: %r' % (source1, result))

# Case 2: same keyword argument supplied twice.
source2 = "{% load kwonly %}{% hi greeting='hi' greeting='hello' %}"
try:
    template = engine.from_string(source2)
    result = template.render(Context())
except TemplateSyntaxError as exc:
    print('Case 2 (%s) raised TemplateSyntaxError: %s' % (source2, exc))
    if "multiple values for keyword argument 'greeting'" not in str(exc):
        failures.append(exc)
else:
    print('Case 2 (%s) rendered: %r' % (source2, result))

if failures:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
