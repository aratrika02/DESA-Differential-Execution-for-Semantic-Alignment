import re

import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        },
    },
    INSTALLED_APPS=[
        'django.contrib.contenttypes',
        'django.contrib.auth',
    ],
    USE_TZ=True,
)
django.setup()

from django.contrib.auth.models import User
from django.db.models import Exists, Q


def stable(message):
    """Drop the object's memory address so the output is deterministic."""
    return re.sub(r'0x[0-9a-f]+', '0x...', message)


# Exists(...) & Q(...) works, as reported in the issue.
print('Exists(...) & Q() ->', stable(repr(Exists(User.objects.all()) & Q())))
print('Exists(...) | Q() ->', stable(repr(Exists(User.objects.all()) | Q())))

# Q(...) & Exists(...) is reported to raise TypeError.
bug = False
try:
    result = Q() & Exists(User.objects.all())
except TypeError as exc:
    message = str(exc)
    print('Q() & Exists(...) raised TypeError:', stable(message))
    if message.startswith('<django.db.models.expressions.Exists object at '):
        bug = True
else:
    print('Q() & Exists(...) ->', stable(repr(result)))

# Q(...) | Exists(...) is reported to raise TypeError as well.
try:
    result = Q() | Exists(User.objects.all())
except TypeError as exc:
    print('Q() | Exists(...) raised TypeError:', stable(str(exc)))
else:
    print('Q() | Exists(...) ->', stable(repr(result)))

if bug:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
