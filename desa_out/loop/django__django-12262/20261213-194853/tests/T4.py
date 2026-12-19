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

@register.inclusion_tag('greeting.html')
def inc_hi(*, greeting):
    return {'greeting': greeting}
''')
    with open(os.path.join(tmpdir, 'greeting.html'), 'w') as f:
        f.write('{{ greeting }} world')
    sys.path.append(tmpdir)
    engine = Engine(dirs=[tmpdir], libraries={'inc': 'issue_kwonly_tags'})

    def compile_tag(source):
        try:
            engine.from_string(source)
        except TemplateSyntaxError as exc:
            observe('duplicate_message', str(exc))
            raise
        else:
            observe('duplicate_message', None)

    case('compile_duplicate', lambda: compile_tag(
        "{% load inc %}{% inc_hi greeting='a' greeting='b' %}"))
