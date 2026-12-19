from desa_obs import case, observe
import datetime
from django.conf import settings

settings.configure(
    DEBUG=True, USE_TZ=True, TIME_ZONE='Africa/Nairobi',
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:', 'TIME_ZONE': 'Asia/Bangkok'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
)
import django
django.setup()
from django.db import connection, models
from django.utils import timezone
from django.utils.dateparse import parse_datetime

class Event(models.Model):
    dt = models.DateTimeField()

    class Meta:
        app_label = 'tzrepro'

def run():
    with connection.schema_editor() as editor:
        editor.create_model(Event)
    dt = datetime.datetime(2011, 9, 1, 23, tzinfo=timezone.get_fixed_timezone(180))
    Event.objects.create(dt=dt)
    with connection.cursor() as cursor:
        cursor.execute('SELECT CAST(dt AS TEXT) FROM tzrepro_event')
        stored = cursor.fetchone()[0]
    observe('stored_wall_time', parse_datetime(stored).isoformat())
    observe('read_back', Event.objects.get().dt.isoformat())
    observe('exact_matches', Event.objects.filter(dt=dt).exists())

case('datetime_round_trip', lambda: run())
