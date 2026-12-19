"""Reproduce: the TIME_ZONE value in DATABASES settings is not used when making
dates timezone-aware for date lookups (MySQL, SQLite, Oracle).

The SQLite backend is used here because it shares the same code path as MySQL
and Oracle: the stored naive datetime is assumed to be in UTC and converted to
the *application* time zone, ignoring the database connection's TIME_ZONE.

App time zone (settings.TIME_ZONE) = Africa/Nairobi (UTC+3)
Database time zone (DATABASES['default']['TIME_ZONE']) = Asia/Bangkok (UTC+7)
"""
import datetime

from django.conf import settings

settings.configure(
    DEBUG=True,
    USE_TZ=True,
    TIME_ZONE='Africa/Nairobi',
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
            'TIME_ZONE': 'Asia/Bangkok',
        },
    },
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
)

import django  # noqa: E402

django.setup()

from django.db import connection, models  # noqa: E402
from django.db.models.functions import ExtractHour  # noqa: E402
from django.utils import timezone  # noqa: E402

ICT = timezone.get_fixed_timezone(420)   # Asia/Bangkok, UTC+7 (database tz)
EAT = timezone.get_fixed_timezone(180)   # Africa/Nairobi, UTC+3 (app tz)


class Event(models.Model):
    dt = models.DateTimeField()

    class Meta:
        app_label = 'tzrepro'


with connection.schema_editor() as editor:
    editor.create_model(Event)

# 2011-09-02 03:00:00 in the database time zone (Asia/Bangkok)
# == 2011-09-01 20:00:00 UTC
# == 2011-09-01 23:00:00 in the app time zone (Africa/Nairobi)
dt = datetime.datetime(2011, 9, 2, 3, 0, 0, tzinfo=ICT)
Event.objects.create(dt=dt)

with connection.cursor() as cursor:
    cursor.execute('SELECT dt FROM tzrepro_event')
    stored = cursor.fetchone()[0]
print('value stored in the database (naive, database tz):', stored)

read_back = Event.objects.get().dt
print('value read back through the ORM:', read_back, '(expected', dt, ')')

qs = Event.objects.filter(dt__date=datetime.date(2011, 9, 1))
print('SQL for dt__date=2011-09-01:', qs.query)
found_app_tz_date = qs.exists()
print('filter(dt__date=date(2011, 9, 1)).exists() ->', found_app_tz_date,
      '(expected True: 2011-09-01 23:00 in Africa/Nairobi)')

qs2 = Event.objects.filter(dt__date=datetime.date(2011, 9, 2))
found_utc_date = qs2.exists()
print('filter(dt__date=date(2011, 9, 2)).exists() ->', found_utc_date,
      '(expected False: that is the date in UTC, not in Africa/Nairobi)')

hour = Event.objects.annotate(h=ExtractHour('dt')).get().h
print('ExtractHour(dt) ->', hour, '(expected 23: 2011-09-01 23:00 in Africa/Nairobi)')

if found_app_tz_date is False and found_utc_date is True and hour == 6:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
