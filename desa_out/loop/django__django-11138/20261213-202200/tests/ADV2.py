from desa_obs import case, observe
import datetime
from types import SimpleNamespace
from django.conf import settings

settings.configure(
    DEBUG=True, USE_TZ=True, TIME_ZONE='Africa/Nairobi',
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:', 'TIME_ZONE': 'Asia/Bangkok'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
)
import django
django.setup()
import pytz
from django.db import connection, models
from django.db.models.functions import ExtractMonth, ExtractWeekDay
from django.test.utils import override_settings
from django.utils import timezone


class Event(models.Model):
    dt = models.DateTimeField()

    class Meta:
        app_label = 'tzrepro2'


def setup():
    with connection.schema_editor() as editor:
        editor.create_model(Event)
    Event.objects.create(dt=datetime.datetime(2011, 10, 1, 3, tzinfo=timezone.get_fixed_timezone(420)))
    return True


def ext(fn):
    return lambda: Event.objects.annotate(v=fn('dt')).get().v


case('setup', setup)
case('extract_month', ext(ExtractMonth))
case('extract_week_day', ext(ExtractWeekDay))


def mysql_ops(db_tz):
    from django.db.backends.mysql.operations import DatabaseOperations
    conn = SimpleNamespace(timezone_name=db_tz, timezone=pytz.timezone(db_tz),
                           settings_dict={'TIME_ZONE': None if db_tz == 'UTC' else db_tz})
    return DatabaseOperations(conn)


def qw(db_tz, target, check):
    ops = mysql_ops(db_tz)
    sqls = [ops.datetime_trunc_sql('quarter', 'f', target), ops.datetime_trunc_sql('week', 'f', target)]
    return [check(s) for s in sqls]


def default_utc():
    ops = mysql_ops('UTC')
    sqls = [ops.datetime_trunc_sql('week', 'f', 'Africa/Nairobi'), ops.datetime_cast_date_sql('f', 'Africa/Nairobi')]
    return ['CONVERT_TZ' in s and 'Africa/Nairobi' in s for s in sqls]


def tz_off():
    with override_settings(USE_TZ=False):
        ops = mysql_ops('UTC')
        sqls = [ops.datetime_trunc_sql('week', 'f', None), ops.datetime_cast_date_sql('f', None)]
        return ['CONVERT_TZ' in s for s in sqls]


case('mysql_quarter_week_db_source', lambda: qw('Asia/Bangkok', 'Africa/Nairobi', lambda s: 'Asia/Bangkok' in s))
case('mysql_quarter_week_same_zone_utc', lambda: qw('Europe/Paris', 'Europe/Paris', lambda s: "'UTC'" in s))
case('mysql_default_utc_db_converts', default_utc)
case('mysql_use_tz_off', tz_off)
