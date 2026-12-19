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
from django.db.models.functions import TruncMonth, TruncQuarter, TruncHour
from django.utils import timezone

EAT = timezone.get_fixed_timezone(180)


class Event(models.Model):
    dt = models.DateTimeField()

    class Meta:
        app_label = 'tzrepro'


def setup():
    with connection.schema_editor() as editor:
        editor.create_model(Event)
    Event.objects.create(dt=datetime.datetime(2011, 10, 1, 3, tzinfo=timezone.get_fixed_timezone(420)))
    return True


def trunc(fn):
    def run():
        v = Event.objects.annotate(t=fn('dt')).get().t
        return timezone.localtime(v, EAT).isoformat()
    return run


case('setup', setup)
case('trunc_month', trunc(TruncMonth))
case('trunc_quarter', trunc(TruncQuarter))
case('trunc_hour', trunc(TruncHour))


def mysql_ops(db_tz):
    from django.db.backends.mysql.operations import DatabaseOperations
    conn = SimpleNamespace(timezone_name=db_tz, timezone=pytz.timezone(db_tz),
                           settings_dict={'TIME_ZONE': db_tz})
    return DatabaseOperations(conn)


def same_zone():
    sql = mysql_ops('Europe/Paris').datetime_cast_date_sql('f', 'Europe/Paris')
    return "'UTC'" in sql


def diff_zone_src():
    sql = mysql_ops('Asia/Bangkok').datetime_cast_date_sql('f', 'Africa/Nairobi')
    return 'Asia/Bangkok' in sql


def diff_zone_utc():
    sql = mysql_ops('Asia/Bangkok').datetime_cast_date_sql('f', 'Africa/Nairobi')
    return "'UTC'" in sql


def others():
    ops = mysql_ops('Asia/Bangkok')
    sqls = [
        ops.datetime_extract_sql('hour', 'f', 'Africa/Nairobi'),
        ops.datetime_trunc_sql('day', 'f', 'Africa/Nairobi'),
        ops.datetime_cast_time_sql('f', 'Africa/Nairobi'),
    ]
    return ['Asia/Bangkok' in s for s in sqls]


case('mysql_same_zone_utc_literal', same_zone)
case('mysql_diff_zone_has_db_source', diff_zone_src)
case('mysql_diff_zone_utc_literal', diff_zone_utc)
case('mysql_extract_trunc_db_source', others)
