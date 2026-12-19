from desa_obs import case, observe

from datetime import datetime, timezone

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
from django.db import connection
from django.db.models import Exists, OuterRef, Q


def matches():
    with connection.schema_editor() as schema:
        schema.create_model(User)
    joined = datetime(2000, 1, 1, tzinfo=timezone.utc)
    User.objects.bulk_create([
        User(username=name, is_active=active, is_staff=staff, date_joined=joined)
        for name, active, staff in [
            ('both', True, True), ('q_only', True, False),
            ('exists_only', False, True), ('neither', False, False),
        ]
    ])
    exists = Exists(User.objects.filter(pk=OuterRef('pk'), is_staff=True))
    try:
        condition = Q(is_active=True) & exists
    except TypeError:
        raise TypeError from None
    return sorted(User.objects.filter(condition).values_list('username', flat=True))


case('and_matches', lambda: matches())
