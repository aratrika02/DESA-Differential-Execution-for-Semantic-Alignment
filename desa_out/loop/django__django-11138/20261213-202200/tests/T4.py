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

class Event(models.Model):
    dt = models.DateTimeField()

    class Meta:
        app_label = 'tzrepro'

def run():
    with connection.schema_editor() as editor:
        editor.create_model(Event)
    Event.objects.create(dt=datetime.datetime(2011, 9, 2, 3, tzinfo=timezone.get_fixed_timezone(420)))
    observe('local_time_matches', Event.objects.filter(dt__time=datetime.time(23, 0)).exists())
    observe('utc_assumption_time_matches', Event.objects.filter(dt__time=datetime.time(6, 0)).exists())

case('time_lookup', lambda: run())
