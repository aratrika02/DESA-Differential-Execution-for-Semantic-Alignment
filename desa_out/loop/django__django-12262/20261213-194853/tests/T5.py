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

@register.simple_tag
def hello(*, greeting='hello'):
    return f'{greeting} world'
''')
    sys.path.append(tmpdir)
    engine = Engine(libraries={'kwonly': 'issue_kwonly_tags'})

    def render(source):
        return str.__str__(engine.from_string('{% load kwonly %}' + source).render(Context()))

    case('assign_override', lambda: render("{% hello greeting='hi' as v %}[{{ v }}]"))
    case('assign_default', lambda: render('{% hello as v %}[{{ v }}]'))
