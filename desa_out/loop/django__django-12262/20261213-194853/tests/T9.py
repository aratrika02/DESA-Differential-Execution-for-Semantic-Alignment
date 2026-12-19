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
''')
    sys.path.append(tmpdir)
    engine = Engine(libraries={'kwonly': 'issue_kwonly_tags'})

    def render(source):
        return str.__str__(engine.from_string('{% load kwonly %}' + source).render(Context()))

    def compile_duplicate():
        try:
            engine.from_string('{% load kwonly %}{% one_default one=1 one=2 %}')
        except TemplateSyntaxError as exc:
            observe('duplicate_message', str(exc))
            raise
        else:
            observe('duplicate_message', None)

    case('omit_positional_default', lambda: render('{% one_default 37 %}'))
    case('override_by_keyword', lambda: render("{% one_default 37 two='x' %}"))
    case('duplicate_keyword', lambda: compile_duplicate())
