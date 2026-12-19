from desa_obs import case, observe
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

from django.template import TemplateSyntaxError
from django.template.base import Parser, Token, TokenType
from django.contrib.admin.templatetags.base import InclusionAdminNode


def func(context, *, greeting='hello'):
    return {'greeting': greeting}


def func_req(context, *, name, greeting='hello'):
    return {'name': name}


def build(f, contents):
    parser = Parser([])
    token = Token(TokenType.BLOCK, contents)
    return InclusionAdminNode(parser, token, func=f, template_name='x.html')


def keys(f, contents):
    return sorted(build(f, contents).kwargs)


def msg(f, contents, obs):
    try:
        build(f, contents)
    except TemplateSyntaxError as exc:
        observe(obs, str(exc))
        raise
    observe(obs, None)


case('admin_override', lambda: observe('admin_override_keys', keys(func, "adm greeting='hi'")))
case('admin_default', lambda: observe('admin_default_keys', keys(func, 'adm')))
case('admin_dup', lambda: msg(func, "adm greeting='a' greeting='b'", 'admin_dup_message'))
case('admin_unknown', lambda: msg(func, "adm other='a'", 'admin_unknown_message'))
case('admin_required', lambda: observe('admin_required_keys', keys(func_req, "adm name='n'")))
