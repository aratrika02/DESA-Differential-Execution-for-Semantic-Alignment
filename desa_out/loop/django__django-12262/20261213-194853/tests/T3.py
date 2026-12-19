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

from django.template import Context, Engine

with tempfile.TemporaryDirectory() as tmpdir:
    with open(os.path.join(tmpdir, 'issue_kwonly_tags.py'), 'w') as f:
        f.write('''from django import template
register = template.Library()

@register.inclusion_tag('greeting.html')
def inc_hello(*, greeting='hello'):
    return {'greeting': greeting}
''')
    with open(os.path.join(tmpdir, 'greeting.html'), 'w') as f:
        f.write('{{ greeting }} world')
    sys.path.append(tmpdir)
    engine = Engine(dirs=[tmpdir], libraries={'inc': 'issue_kwonly_tags'})

    def render(source):
        return str.__str__(engine.from_string('{% load inc %}' + source).render(Context()))

    case('inclusion_override', lambda: render("{% inc_hello greeting='hi' %}"))
    case('inclusion_default', lambda: render('{% inc_hello %}'))
