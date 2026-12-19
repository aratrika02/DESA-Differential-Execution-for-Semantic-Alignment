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


def guarded(fn):
    try:
        return type(fn()).__name__
    except TypeError:
        raise TypeError from None


case('q_nonempty_and_exists', lambda: guarded(lambda: Q(is_active=True) & ex()))
case('q_nonempty_or_exists', lambda: guarded(lambda: Q(is_active=True) | ex()))
case('q_and_negated_exists', lambda: guarded(lambda: Q(is_active=True) & ~ex()))


def exists_f(op):
    try:
        return type(op(ex(), F('username'))).__name__
    except NotImplementedError:
        raise NotImplementedError from None


case('exists_and_f', lambda: exists_f(lambda a, b: a & b))
case('exists_or_f', lambda: exists_f(lambda a, b: a | b))
case('bitand', lambda: type(F('id').bitand(1)).__name__)
case('bitxor', lambda: type(F('id').bitxor(1)).__name__)
case('bitshifts', lambda: [type(F('id').bitleftshift(1)).__name__, type(F('id').bitrightshift(1)).__name__])
