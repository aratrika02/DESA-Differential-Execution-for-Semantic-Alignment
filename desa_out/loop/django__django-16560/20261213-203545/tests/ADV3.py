from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=True,
)
django.setup()

from django.db import models
from django.db.models.functions import Lower

def ue(**kw):
    return models.UniqueConstraint(Lower('name'), name='u', **kw)

def plain():
    return [ue() == ue(), ue(violation_error_message='A') == ue(violation_error_message='B')]

def repr_msg():
    return repr(models.UniqueConstraint(fields=['name'], name='u', violation_error_message='X'))

case('uq_eq_plain', plain)
case('uq_repr_message', repr_msg)
case('uq_eq_code_vs_none', lambda: ue(violation_error_code='dup') == ue())
case('uq_eq_same_code_expr', lambda: ue(violation_error_code='dup', violation_error_message='M') == ue(violation_error_code='dup', violation_error_message='M'))
case('uq_eq_none_code', lambda: ue(violation_error_code=None) == ue())
