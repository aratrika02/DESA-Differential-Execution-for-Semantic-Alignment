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

from django.template import Context, Engine, TemplateSyntaxError

with tempfile.TemporaryDirectory() as tmpdir:
    with open(os.path.join(tmpdir, 'issue_kwonly_tags.py'), 'w') as f:
        f.write('''from django import template
register = template.Library()

@register.simple_tag
def one_default(one, two='hi'):
    return f'{one} {two}'

@register.simple_tag
def varkw_func(one, **kwargs):
    return f"{one} {kwargs['anything']}"
''')
    sys.path.append(tmpdir)
    engine = Engine(libraries={'kwonly': 'issue_kwonly_tags'})

    def compile_unknown():
        try:
            engine.from_string("{% load kwonly %}{% one_default 37 three='x' %}")
        except TemplateSyntaxError as exc:
            observe('unknown_message', str(exc))
            raise
        else:
            observe('unknown_message', None)

    case('unknown_keyword', lambda: compile_unknown())
    case('extra_keyword', lambda: str.__str__(engine.from_string(
        '{% load kwonly %}{% varkw_func 1 anything=2 %}'
    ).render(Context())))
