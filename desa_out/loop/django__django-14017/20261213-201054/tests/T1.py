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
from django.db.models import Exists, Q


def combine():
    try:
        return Q() & Exists(User.objects.all())
    except TypeError:
        # The original message includes the Exists object's memory address.
        raise TypeError from None


case('empty_q_and_exists', lambda: combine())
