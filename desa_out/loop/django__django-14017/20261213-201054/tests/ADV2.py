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

from django.contrib.auth.models import User
from django.db.models import Exists, F, Q


def ex():
    return Exists(User.objects.all())


def chained():
    try:
        return type(Q(is_active=True) & ex() & Q(is_staff=True)).__name__
    except TypeError:
        raise TypeError from None


def sql(op):
    try:
        cond = op(Q(is_active=True), ex())
    except TypeError:
        raise TypeError from None
    return 'EXISTS' in str(User.objects.filter(cond).query)


def rev(fn):
    e = fn()
    return [type(e).__name__, e.connector, type(e.lhs).__name__, type(e.rhs).__name__]


case('chained_and', chained)
case('or_sql_has_exists', lambda: sql(lambda a, b: a | b))
case('and_sql_has_exists', lambda: sql(lambda a, b: a & b))
case('radd', lambda: rev(lambda: 1 + F('id')))
case('rsub', lambda: rev(lambda: 2 - F('id')))
case('rmul', lambda: rev(lambda: 3 * F('id')))
