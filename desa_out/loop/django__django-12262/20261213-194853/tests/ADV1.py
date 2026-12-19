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
    with open(os.path.join(tmpdir, 'adv_ctx_tags.py'), 'w') as f:
        f.write('''from django import template
register = template.Library()

@register.simple_tag(takes_context=True)
def ctx_hello(context, *, greeting='hello'):
    return f"{context['name']} {greeting}"

@register.simple_tag
def va(*args, greeting='x'):
    return ','.join(args) + ' ' + greeting
''')
    sys.path.append(tmpdir)
    engine = Engine(libraries={'t': 'adv_ctx_tags'})

    def render(source):
        return str.__str__(engine.from_string('{% load t %}' + source).render(Context({'name': 'bob'})))

    def compile_msg(source, obs):
        try:
            engine.from_string('{% load t %}' + source)
        except TemplateSyntaxError as exc:
            observe(obs, str(exc))
            raise
        else:
            observe(obs, None)

    case('ctx_override', lambda: render("{% ctx_hello greeting='hi' %}"))
    case('ctx_default', lambda: render('{% ctx_hello %}'))
    case('ctx_dup', lambda: compile_msg("{% ctx_hello greeting='a' greeting='b' %}", 'ctx_dup_message'))
    case('varargs_override', lambda: render('{% va "a" "b" greeting="hi" %}'))

    from django import template
    lib = template.Library()

    def define_bad():
        @lib.simple_tag(takes_context=True)
        def bad(ctx, *, greeting='x'):
            return greeting
        return 'ok'

    def bad_tag():
        @lib.simple_tag(takes_context=True)
        def nocontext(first, *, greeting='x'):
            return greeting
        e2 = Engine(libraries={})
        e2.template_libraries['bl'] = lib
        try:
            e2.from_string('{% load bl %}{% nocontext %}')
        except TemplateSyntaxError as exc:
            observe('ctx_bad_message', str(exc))
            raise
        observe('ctx_bad_message', None)

    case('bad_tag', bad_tag)
