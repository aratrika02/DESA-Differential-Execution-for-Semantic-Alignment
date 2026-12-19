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

Q = models.Q(price__gte=0)

def chk(code=None):
    if code is None:
        return models.CheckConstraint(check=Q, name='price_gte_0')
    return models.CheckConstraint(check=Q, name='price_gte_0', violation_error_code=code)

def uq(code):
    return models.UniqueConstraint(fields=['name'], name='unique_name', violation_error_code=code)

def default_eq_and_repr():
    return [chk() == chk(), repr(chk())]

case('check_eq_same_code', lambda: chk('a') == chk('a'))
case('check_eq_diff_code', lambda: chk('a') == chk('b'))
case('check_eq_code_vs_none', lambda: chk('a') == chk())
case('unique_eq_same_code', lambda: uq('a') == uq('a'))
case('unique_eq_diff_code', lambda: uq('a') == uq('b'))
case('default_eq_and_repr', default_eq_and_repr)
