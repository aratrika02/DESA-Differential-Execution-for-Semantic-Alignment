from desa_obs import case, observe
import os
import sys
import tempfile

import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=[],
    TEMPLATES=[{'BACKEND': 'django.template.backends.django.DjangoTemplates',
                'DIRS': [], 'APP_DIRS': False, 'OPTIONS': {}}],
)
django.setup()

from django.template import Engine, TemplateSyntaxError

with tempfile.TemporaryDirectory() as tmpdir:
    with open(os.path.join(tmpdir, 'issue_kwonly_tags.py'), 'w') as f:
        f.write('''from django import template
register = template.Library()

@register.simple_tag
def hi(*, greeting):
    return f'{greeting} world'

@register.simple_tag
def hello(*, greeting='hello'):
    return f'{greeting} world'
''')
    sys.path.append(tmpdir)
    engine = Engine(libraries={'kwonly': 'issue_kwonly_tags'})

    def compile_tag(source, message_obs):
        try:
            engine.from_string('{% load kwonly %}' + source)
        except TemplateSyntaxError as exc:
            observe(message_obs, str(exc))
            raise
        else:
            observe(message_obs, None)

    case('repeat_required', lambda: compile_tag(
        "{% hi greeting='hi' greeting='hello' %}", 'required_message'))
    case('repeat_defaulted', lambda: compile_tag(
        "{% hello greeting='a' greeting='b' %}", 'defaulted_message'))
